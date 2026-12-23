from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("industry", "0028_booking_guest_id")]
    operations = [
        migrations.AddField(model_name="vantripload", name="loss_reason", field=models.CharField(blank=True, max_length=12, choices=[("spoilage", "Spoilage"), ("damage", "Damaged"), ("missing", "Unexplained shortage"), ("other", "Other")])),
        migrations.AddField(model_name="vantrip", name="vehicle_plate", field=models.CharField(blank=True, max_length=30)),
        migrations.AddField(model_name="vantripsale", name="receiver_name", field=models.CharField(blank=True, max_length=150)),
        migrations.AddField(model_name="vantripsale", name="delivery_signature", field=models.TextField(blank=True, editable=False)),
        migrations.AddField(model_name="vantripsale", name="delivered_at", field=models.DateTimeField(blank=True, null=True)),
    ]
