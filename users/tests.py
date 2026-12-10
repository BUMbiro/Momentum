from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from .models import User

PASSWORD = "StrongPass123"
REGISTER_URL = "/api/users/register/"
TOKEN_URL = "/api/token/"
ME_URL = "/api/users/me/"


class UserAuthTests(APITestCase):
    def setUp(self):
        self.payload = {
            "email": "ivan@example.com",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "first_name": "Иван",
        }

    def test_register_creates_user_with_hashed_password(self):
        response = self.client.post(REGISTER_URL, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email="ivan@example.com")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotIn("password", response.data)

    def test_register_rejects_password_mismatch(self):
        payload = {**self.payload, "password_confirm": "OtherPass123"}
        response = self.client.post(REGISTER_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_confirm", response.data)

    def test_register_rejects_weak_password(self):
        payload = {**self.payload, "password": "123", "password_confirm": "123"}
        response = self.client.post(REGISTER_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

    def test_register_rejects_duplicate_email(self):
        User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        response = self.client.post(REGISTER_URL, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_token_obtained_with_email(self):
        User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        response = self.client.post(
            TOKEN_URL, {"email": "ivan@example.com", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_token_rejects_wrong_password(self):
        User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        response = self.client.post(
            TOKEN_URL, {"email": "ivan@example.com", "password": "wrong"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_returns_new_access(self):
        User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        tokens = self.client.post(
            TOKEN_URL, {"email": "ivan@example.com", "password": PASSWORD}, format="json"
        ).data
        response = self.client.post(
            "/api/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_me_requires_authentication(self):
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_current_user(self):
        user = User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        self.client.force_authenticate(user)
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "ivan@example.com")

    def test_me_cannot_change_email(self):
        user = User.objects.create_user(email="ivan@example.com", password=PASSWORD)
        self.client.force_authenticate(user)
        self.client.patch(ME_URL, {"email": "hacker@example.com"}, format="json")
        user.refresh_from_db()
        self.assertEqual(user.email, "ivan@example.com")


class UserManagerTests(APITestCase):
    def test_create_user_requires_email(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password=PASSWORD)

    def test_create_superuser_sets_flags(self):
        admin = User.objects.create_superuser(email="root@example.com", password=PASSWORD)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_create_superuser_rejects_non_staff(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                email="root@example.com", password=PASSWORD, is_staff=False
            )


class CorsTests(APITestCase):
    @override_settings(CORS_ALLOW_ALL_ORIGINS=True)
    def test_cors_header_for_frontend_origin(self):
        response = self.client.get("/api/habits/public/", HTTP_ORIGIN="http://localhost:3000")
        self.assertIn("access-control-allow-origin", response.headers)

    @override_settings(CORS_ALLOW_ALL_ORIGINS=True)
    def test_cors_preflight_request(self):
        response = self.client.options(
            "/api/habits/",
            HTTP_ORIGIN="http://example.com",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access-control-allow-methods", response.headers)
