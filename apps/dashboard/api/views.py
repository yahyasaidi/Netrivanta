from django.http import Http404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dashboard import selectors


class SummaryView(APIView):
    def get(self, request):
        return Response(selectors.summary(request.user))


class ChartView(APIView):
    def get(self, request, name):
        if name not in selectors.CHARTS:
            raise Http404
        return Response(selectors.chart(request.user, name, request.query_params.get("source")))
