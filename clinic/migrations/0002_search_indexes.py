from django.db import migrations


def create_indexes(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        schema_editor.execute(
            "CREATE INDEX clinic_name_search ON clinic_account USING gin (UPPER(name::text) gin_trgm_ops)"
        )
        schema_editor.execute(
            "CREATE INDEX clinic_code_search ON clinic_patient USING gin (UPPER(code::text) gin_trgm_ops)"
        )


def remove_indexes(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("DROP INDEX clinic_name_search")
        schema_editor.execute("DROP INDEX clinic_code_search")


class Migration(migrations.Migration):
    dependencies = [("clinic", "0001_initial")]
    operations = [migrations.RunPython(create_indexes, remove_indexes)]
