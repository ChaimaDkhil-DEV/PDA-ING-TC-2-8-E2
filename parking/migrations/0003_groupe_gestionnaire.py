from django.db import migrations


def creer_groupe(apps, schema_editor):
    # Nom figé ici : une migration ne doit pas dépendre du code actuel.
    apps.get_model('auth', 'Group').objects.get_or_create(name='Gestionnaire')


class Migration(migrations.Migration):
    """Rôle « gestionnaire » (US4)."""

    dependencies = [
        ('parking', '0002_us2_stationnement_carte'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        # Le retour arrière garde le groupe : des comptes peuvent y être rattachés.
        migrations.RunPython(creer_groupe, migrations.RunPython.noop),
    ]
