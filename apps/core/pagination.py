from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """The default pagination applied to every list endpoint in the API.

    25 results per page by default. Clients can ask for more with ?page_size=N,
    but we cap it at 100 to keep single responses from getting unwieldy.
    """

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100
