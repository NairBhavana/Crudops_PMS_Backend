from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import CompanyExpense, ExpenseCategory
from .company_expense_serializers import (
    CompanyExpenseSerializer,
    ExpenseCategorySerializer,
)


class CompanyExpenseListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/company-expenses/
    POST /api/company-expenses/
    """

    serializer_class = CompanyExpenseSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CompanyExpense.objects.select_related(
            "category",
            "created_by",
        ).order_by("-expense_date", "-id")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CompanyExpenseDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/company-expenses/<id>/
    PATCH  /api/company-expenses/<id>/
    PUT    /api/company-expenses/<id>/
    DELETE /api/company-expenses/<id>/
    """

    queryset = CompanyExpense.objects.select_related(
        "category",
        "created_by",
    ).all()

    serializer_class = CompanyExpenseSerializer
    permission_classes = [IsAuthenticated]


class CompanyExpenseCategoryListCreateView(
    generics.ListCreateAPIView
):
    """
    GET  /api/company-expense-categories/
    POST /api/company-expense-categories/
    """

    queryset = ExpenseCategory.objects.all().order_by("name")
    serializer_class = ExpenseCategorySerializer
    permission_classes = [IsAuthenticated]