from rest_framework import serializers

from .models import CompanyExpense, ExpenseCategory


class ExpenseCategorySerializer(serializers.ModelSerializer):
    name = serializers.CharField(
        max_length=100,
        allow_blank=False,
        trim_whitespace=True,
    )

    class Meta:
        model = ExpenseCategory
        fields = ["id", "name"]

    def validate_name(self, value):
        value = value.strip()

        queryset = ExpenseCategory.objects.filter(name__iexact=value)

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "This category already exists."
            )

        return value


class CompanyExpenseSerializer(serializers.ModelSerializer):
    # Accepts and returns a category name, e.g. "Office Rent".
    category = serializers.SlugRelatedField(
        slug_field="name",
        queryset=ExpenseCategory.objects.all(),
    )

    class Meta:
        model = CompanyExpense
        fields = [
            "id",
            "title",
            "category",
            "expense_date",
            "amount",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Expense title cannot be empty."
            )

        return value