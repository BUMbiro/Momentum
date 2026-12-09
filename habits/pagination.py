from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response


class HabitPagination(LimitOffsetPagination):
    """
    Пагинация по умолчанию: 5 привычек на страницу.
    Параметры запроса: ?limit=N&offset=M.
    В ответе: count, limit, offset, next, previous, results.
    """

    default_limit = 5
    max_limit = 50

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.count,
                "limit": self.limit,
                "offset": self.offset,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "required": ["count", "limit", "offset", "results"],
            "properties": {
                "count": {"type": "integer", "example": 12},
                "limit": {"type": "integer", "example": 5},
                "offset": {"type": "integer", "example": 0},
                "next": {
                    "type": "string",
                    "format": "uri",
                    "nullable": True,
                },
                "previous": {
                    "type": "string",
                    "format": "uri",
                    "nullable": True,
                },
                "results": schema,
            },
        }
