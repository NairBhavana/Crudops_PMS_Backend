
from django.db import migrations


def repair_missing_database_objects(apps, schema_editor):
    connection = schema_editor.connection

    ProjectMilestoneHistory = apps.get_model(
        "projects",
        "ProjectMilestoneHistory",
    )

    ProjectAdditionalRequirement = apps.get_model(
        "projects",
        "ProjectAdditionalRequirement",
    )

    existing_tables = set(connection.introspection.table_names())

    # Recreate the milestone history table if it is missing.
    history_table = ProjectMilestoneHistory._meta.db_table

    if history_table not in existing_tables:
        schema_editor.create_model(ProjectMilestoneHistory)
        existing_tables.add(history_table)

    # Restore the missing updated_by column if necessary.
    requirement_table = ProjectAdditionalRequirement._meta.db_table

    if requirement_table in existing_tables:
        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor,
                    requirement_table,
                )
            }

        updated_by_field = ProjectAdditionalRequirement._meta.get_field(
            "updated_by"
        )

        if updated_by_field.column not in columns:
            schema_editor.add_field(
                ProjectAdditionalRequirement,
                updated_by_field,
            )


class Migration(migrations.Migration):

    dependencies = [
    ("projects", "0013_projectmilestone_amount_paid"),
    ]

    operations = [
        migrations.RunPython(
            repair_missing_database_objects,
            migrations.RunPython.noop,
        ),
    ]
