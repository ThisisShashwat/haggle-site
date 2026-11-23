from django.db import migrations, models


def number_ships(apps, schema_editor):
    """Number every shipped ship from 1 for its owner and week, oldest first (ties by id). Drafts stay without one.
    Safe to run again: it gives every ship the number it already has."""
    Ship = apps.get_model("competitions", "Ship")
    seen = {}
    for pk, rsvp_id, competition in Ship.objects.exclude(status="draft").order_by("created", "pk").values_list("pk", "rsvp_id", "competition"):
        seen[rsvp_id, competition] = seen.get((rsvp_id, competition), 0) + 1
        Ship.objects.filter(pk=pk).update(number=seen[rsvp_id, competition])


def number_findings(apps, schema_editor):
    """A draft that was blocked with "Nothing changed since ship #..." stored the earlier ship's id. Add its number,
    so the sentence never prints the id."""
    Ship = apps.get_model("competitions", "Ship")
    for draft in Ship.objects.filter(status="draft").only("findings"):
        stale = [f for f in draft.findings if f.get("code") == "same_commit" and "number" not in f]
        for finding in stale:
            finding["number"] = Ship.objects.filter(pk=finding.get("ship")).values_list("number", flat=True).first()
        if stale:
            draft.save(update_fields=["findings"])


class Migration(migrations.Migration):

    dependencies = [
        ('competitions', '0010_trial_rsvp'),
    ]

    operations = [
        migrations.AddField(
            model_name='ship',
            name='number',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.RunPython(number_ships, migrations.RunPython.noop),
        migrations.RunPython(number_findings, migrations.RunPython.noop),
    ]
