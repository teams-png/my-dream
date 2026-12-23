import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _l

from apps.common.validators import validate_upload_file

from apps.tenants.models import TenantScopedModel

RATE_UNITS = [("hour", "Per hour"), ("day", "Per day"), ("night", "Per night"), ("month", "Per month"),
              ("event", "Per booking")]


# ----------------------------------------------------------------- bookings

class BookableResource(TenantScopedModel):
    """A room, vehicle, piece of equipment, hall or desk that customers book by time."""
    KINDS = [("room", "Room"), ("vehicle", "Vehicle"), ("equipment", "Equipment"), ("hall", "Hall"),
             ("space", "Space / desk"), ("other", "Other")]
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, choices=KINDS, default="other")
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    rate_unit = models.CharField(max_length=8, choices=RATE_UNITS, default="day")
    capacity = models.PositiveSmallIntegerField(default=1, help_text="Guests / seats (0 = not relevant).")
    details = models.CharField(max_length=255, blank=True, help_text="e.g. plate number, floor, size, features.")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    product = models.ForeignKey("inventory.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Service product used on invoices; created automatically.")

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Booking(TenantScopedModel):
    STATUS = [("reserved", "Reserved"), ("checked_in", "Checked in"), ("completed", "Completed"),
              ("cancelled", "Cancelled"), ("no_show", "No-show")]
    ACTIVE = ("reserved", "checked_in")
    number = models.CharField(max_length=20, blank=True)
    resource = models.ForeignKey(BookableResource, on_delete=models.PROTECT, related_name="bookings")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="bookings")
    start = models.DateTimeField()
    end = models.DateTimeField()
    guests = models.PositiveSmallIntegerField(default=1)
    guest_id = models.CharField(max_length=80, blank=True, help_text="ID proof type and number, for the guest register.")
    coming_from = models.CharField(max_length=120, blank=True)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    rate_unit = models.CharField(max_length=8, choices=RATE_UNITS)
    advance = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                  help_text="Paid in advance; applied to the invoice at check-out.")
    advance_method = models.CharField(max_length=10, default="cash")
    advance_date = models.DateField(null=True, blank=True)
    security_deposit = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                           help_text="Refundable; held and returned, not income.")
    deposit_returned = models.BooleanField(default=False)
    extras = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    extras_note = models.CharField(max_length=255, blank=True)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=STATUS, default="reserved")
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start"]
        indexes = [models.Index(fields=["company", "resource", "start"]), models.Index(fields=["company", "status"])]

    def __str__(self):
        return self.number or f"Booking {self.pk}"


# ----------------------------------------------------------------- sell by weight

class ScaleSettings(TenantScopedModel):
    """
    How the shop's weighing scale prints its EAN-13 labels, e.g. 21 00123 01250 7:
    prefix "21", item code "00123", value "01250" (1.250 kg or 12.50 price), check digit.
    """
    VALUE_TYPES = [("weight", "Weight (kg)"), ("price", "Price")]
    prefixes = models.CharField(max_length=60, default="20,21,22,23,24,25,26,27,28,29",
                                help_text="Barcode prefixes the scale uses, comma separated.")
    code_digits = models.PositiveSmallIntegerField(default=5, help_text="Digits of the item code after the prefix.")
    value_type = models.CharField(max_length=8, choices=VALUE_TYPES, default="weight")
    value_decimals = models.PositiveSmallIntegerField(default=3, help_text="3 = grams (weight), 2 = cents (price).")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company"], name="one_scale_setting_per_company")]

    @classmethod
    def load(cls, company):
        obj, _ = cls.objects.get_or_create(company=company)
        return obj

    def as_dict(self):
        return {"prefixes": [p.strip() for p in self.prefixes.split(",") if p.strip()], "codeDigits": self.code_digits,
                "valueType": self.value_type, "decimals": self.value_decimals}


# ----------------------------------------------------------------- education

class Course(TenantScopedModel):
    """A course, class or batch students enrol in (or a driving package)."""
    BILLING = [("monthly", "Monthly fee"), ("once", "One-time fee")]
    name = models.CharField(max_length=150)
    fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    billing = models.CharField(max_length=8, choices=BILLING, default="monthly")
    schedule = models.CharField(max_length=150, blank=True, help_text="e.g. Sun–Thu 4–6 pm")
    teacher = models.CharField(max_length=120, blank=True)
    capacity = models.PositiveSmallIntegerField(default=0, help_text="0 = no limit")
    is_active = models.BooleanField(default=True)
    product = models.ForeignKey("inventory.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Enrollment(TenantScopedModel):
    STATUS = [("active", "Active"), ("completed", "Completed"), ("withdrawn", "Withdrawn")]
    student = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrollments")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="active")
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    guardian_name = models.CharField(max_length=120, blank=True)
    guardian_phone = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student__name"]

    def __str__(self):
        return f"{self.student} · {self.course}"

    @property
    def fee(self):
        from decimal import Decimal
        return (self.course.fee * (Decimal("100") - self.discount_percent) / Decimal("100")).quantize(Decimal("0.01"))


class FeeCharge(TenantScopedModel):
    """One billed fee: a month ("2026-10") or the one-time fee ("once") of an enrollment."""
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="charges")
    period = models.CharField(max_length=7)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["enrollment", "period"], name="one_fee_per_enrollment_period")]


class AttendanceSession(TenantScopedModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="sessions")
    date = models.DateField()
    taken_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "date"], name="one_attendance_per_course_day")]
        ordering = ["-date"]


class Property(TenantScopedModel):
    KINDS = [("building", "Building"), ("villa", "Villa / house"), ("compound", "Compound"),
             ("commercial", "Commercial"), ("land", "Land / yard")]
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=12, choices=KINDS, default="building")
    address = models.CharField(max_length=255, blank=True)
    owner_name = models.CharField(max_length=150, blank=True, help_text="Landlord, if you manage it for someone else.")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "properties"

    def __str__(self):
        return self.name


class RentalUnit(TenantScopedModel):
    KINDS = [("apartment", "Apartment / flat"), ("villa", "Villa"), ("room", "Room / bed space"), ("shop", "Shop"),
             ("office", "Office"), ("warehouse", "Warehouse"), ("other", "Other")]
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="units")
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=KINDS, default="apartment")
    bedrooms = models.PositiveSmallIntegerField(default=0)
    size = models.CharField(max_length=40, blank=True, help_text="e.g. 120 m²")
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)
    product = models.ForeignKey("inventory.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["property__name", "name"]

    def __str__(self):
        return f"{self.property.name} · {self.name}"


class Lease(TenantScopedModel):
    STATUS = [("active", "Active"), ("ended", "Ended"), ("terminated", "Terminated early")]
    number = models.CharField(max_length=20, blank=True)
    unit = models.ForeignKey(RentalUnit, on_delete=models.PROTECT, related_name="leases")
    tenant = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="leases")
    start_date = models.DateField()
    end_date = models.DateField()
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    due_day = models.PositiveSmallIntegerField(default=1, help_text="Day of the month rent is due (1–28).")
    security_deposit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    deposit_returned = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=STATUS, default="active")
    ended_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.number or f"Lease {self.pk}"


class RentCharge(TenantScopedModel):
    lease = models.ForeignKey(Lease, on_delete=models.CASCADE, related_name="charges")
    period = models.CharField(max_length=7)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period"]
        constraints = [models.UniqueConstraint(fields=["lease", "period"], name="one_rent_per_lease_month")]


class GoldRate(TenantScopedModel):
    """The shop's selling rate per gram for a karat on a day (the latest one applies)."""
    KARATS = [("24K", "24K"), ("22K", "22K"), ("21K", "21K"), ("18K", "18K")]
    karat = models.CharField(max_length=4, choices=KARATS)
    date = models.DateField()
    rate_per_gram = models.DecimalField(max_digits=12, decimal_places=2)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "karat"]
        constraints = [models.UniqueConstraint(fields=["company", "karat", "date"], name="one_gold_rate_per_karat_day")]


class OldGoldExchange(TenantScopedModel):
    """Old gold a customer gives in part payment of a jewellery bill: weight x the day's rate, less a deduction."""
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="old_gold")
    date = models.DateField()
    karat = models.CharField(max_length=4, choices=GoldRate.KARATS)
    weight_grams = models.DecimalField(max_digits=10, decimal_places=3)
    rate_per_gram = models.DecimalField(max_digits=12, decimal_places=2)
    deduction_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    value = models.DecimalField(max_digits=14, decimal_places=2)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class PrescriptionSale(TenantScopedModel):
    """Doctor and prescription details on a pharmacy bill (the Schedule H / H1 register reads these)."""
    invoice = models.OneToOneField("sales.SalesInvoice", on_delete=models.CASCADE, related_name="prescription")
    patient_name = models.CharField(max_length=150, blank=True)
    patient_age = models.CharField(max_length=20, blank=True)
    doctor_name = models.CharField(max_length=150)
    doctor_reg_no = models.CharField(max_length=60, blank=True)
    rx_number = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AttendanceMark(models.Model):
    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name="marks")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="attendance")
    present = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "enrollment"], name="one_mark_per_student_session")]


# ------------------------------------------------------------------ recruitment

class JobOrder(TenantScopedModel):
    """A client's demand: how many people, for which position, on what terms."""
    STATUS = [("open", "Open"), ("on_hold", "On hold"), ("filled", "Filled"), ("closed", "Closed")]
    GENDER = [("any", "Any"), ("male", "Male"), ("female", "Female")]
    number = models.CharField(max_length=20, blank=True)
    client = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="job_orders")
    position = models.CharField(max_length=150)
    vacancies = models.PositiveIntegerField(default=1)
    work_location = models.CharField(max_length=150, blank=True)
    nationality = models.CharField(max_length=100, blank=True, help_text="Preferred nationality, if any.")
    gender = models.CharField(max_length=10, choices=GENDER, default="any")
    salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    benefits = models.CharField(max_length=255, blank=True, help_text="Accommodation, food, transport…")
    requirements = models.TextField(blank=True)
    skills = models.CharField(max_length=255, blank=True, help_text="Comma separated, e.g. MEP, AutoCAD, Gulf licence.")
    min_experience = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    max_age = models.PositiveSmallIntegerField(null=True, blank=True)
    contract_months = models.PositiveIntegerField(null=True, blank=True)
    fee_per_placement = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    guarantee_days = models.PositiveIntegerField(default=90, help_text="Free replacement period after joining.")
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="open")
    publish_online = models.BooleanField(default=False, help_text="Show this job on the careers website.")
    public_summary = models.TextField(blank=True, help_text="What job seekers see. The client's name is never shown.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.number} {self.position}"


class Candidate(TenantScopedModel):
    STATUS = [("available", "Available"), ("in_process", "In process"), ("placed", "Placed"),
              ("not_suitable", "Not suitable")]
    GENDER = [("", "—"), ("male", "Male"), ("female", "Female")]
    number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    nationality = models.CharField(max_length=100, blank=True)
    gender = models.CharField(max_length=10, choices=GENDER, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    passport_no = models.CharField(max_length=30, blank=True)
    passport_expiry = models.DateField(null=True, blank=True)
    trade = models.CharField(max_length=150, blank=True, help_text="Position / skill, e.g. Electrician, Driver, Nurse.")
    experience_years = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    skills = models.CharField(max_length=255, blank=True, help_text="Comma separated, e.g. MEP, AutoCAD, Gulf licence.")
    gulf_experience = models.BooleanField(default=False)
    current_location = models.CharField(max_length=150, blank=True)
    expected_salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    languages = models.CharField(max_length=150, blank=True)
    education = models.CharField(max_length=150, blank=True)
    agent = models.ForeignKey("suppliers.Supplier", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="candidates", help_text="Sub-agent who sent this candidate.")
    cv = models.FileField(upload_to="recruitment/cv/%Y/%m/", blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS, default="available")
    SOURCES = [("office", "Office"), ("website", "Website"), ("agent", "Sub-agent"), ("referral", "Referral")]
    source = models.CharField(max_length=10, choices=SOURCES, default="office")
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                 help_text="Billing record when the candidate pays a fee.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class Placement(TenantScopedModel):
    """One candidate put forward for one job order, followed until they join (or drop out)."""
    STAGES = [("applied", "Applied online"), ("submitted", "CV sent"), ("shortlisted", "Shortlisted"), ("interview", "Interview"),
              ("selected", "Selected"), ("medical", "Medical"), ("visa", "Visa"), ("ticket", "Ticket"),
              ("deployed", "Joined / deployed"), ("rejected", "Rejected"), ("withdrawn", "Withdrawn")]
    ACTIVE = ["applied", "submitted", "shortlisted", "interview", "selected", "medical", "visa", "ticket"]
    MEDICAL = [("", "—"), ("pending", "Pending"), ("fit", "Fit"), ("unfit", "Unfit")]
    job_order = models.ForeignKey(JobOrder, on_delete=models.CASCADE, related_name="placements")
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="placements")
    stage = models.CharField(max_length=12, choices=STAGES, default="submitted")
    interview_at = models.DateTimeField(null=True, blank=True)
    offered_salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    medical_date = models.DateField(null=True, blank=True)
    medical_result = models.CharField(max_length=10, choices=MEDICAL, blank=True)
    visa_number = models.CharField(max_length=50, blank=True)
    visa_expiry = models.DateField(null=True, blank=True)
    ticket_date = models.DateField(null=True, blank=True)
    joining_date = models.DateField(null=True, blank=True)
    guarantee_until = models.DateField(null=True, blank=True)
    fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    candidate_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    candidate_invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    visa_quota = models.ForeignKey("VisaQuota", null=True, blank=True, on_delete=models.SET_NULL, related_name="placements")
    agent_commission = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job_order", "candidate"], name="one_placement_per_job_candidate")]
        ordering = ["-updated_at"]

    @property
    def is_active(self):
        return self.stage in self.ACTIVE


class VisaQuota(TenantScopedModel):
    """Work visas approved for the company (or a client) by profession and nationality."""
    reference = models.CharField(max_length=60, help_text="Approval / block visa number.")
    profession = models.CharField(max_length=120)
    nationality = models.CharField(max_length=80, blank=True)
    gender = models.CharField(max_length=10, choices=JobOrder.GENDER, default="any")
    total = models.PositiveIntegerField(default=1)
    expiry_date = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expiry_date", "profession"]

    def __str__(self):
        return f"{self.reference} · {self.profession}"


class PlacementCost(TenantScopedModel):
    TYPES = [("medical", "Medical"), ("visa", "Visa"), ("ticket", "Air ticket"), ("agent", "Agent commission"),
             ("documents", "Documents / attestation"), ("other", "Other")]
    placement = models.ForeignKey(Placement, on_delete=models.CASCADE, related_name="costs")
    cost_type = models.CharField(max_length=12, choices=TYPES)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    paid_to = models.CharField(max_length=150, blank=True)
    expense = models.ForeignKey("expenses.Expense", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class CareersSite(TenantScopedModel):
    """A recruitment agency's public website: who they are, open jobs and an apply form.
    Applications land in that agency's own candidates and job pipelines only."""
    enabled = models.BooleanField(default=False)
    slug = models.SlugField(max_length=60, unique=True)
    headline = models.CharField(max_length=200, blank=True)
    about = models.TextField(blank=True)
    services = models.TextField(blank=True, help_text="One per line.")
    countries = models.CharField(max_length=255, blank=True, help_text="Countries you recruit for, e.g. Qatar, UAE, Saudi Arabia.")
    whatsapp = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    licence = models.CharField(max_length=120, blank=True, help_text="Recruitment licence number, shown in the footer.")
    accent_color = models.CharField(max_length=7, default="#0f766e")
    ask_passport = models.BooleanField(default=True)
    allowed_origins = models.TextField(blank=True, help_text="Your own website addresses that may send applications, one per line.")
    api_key = models.CharField(max_length=40, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.slug


# ------------------------------------------------------------------ online booking (website / WordPress)

class BookingSite(TenantScopedModel):
    """A business's online booking form: on its own website (widget / WordPress plugin) or a BookPilot page."""
    slug = models.SlugField(max_length=60, unique=True)
    enabled = models.BooleanField(default=True)
    headline = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=255, blank=True, help_text="Shown above the form, e.g. opening hours.")
    accent_color = models.CharField(max_length=7, default="#0f766e")
    whatsapp = models.CharField(max_length=30, blank=True)
    min_notice_hours = models.PositiveSmallIntegerField(default=1)
    max_days_ahead = models.PositiveSmallIntegerField(default=90)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.slug


class OnlineBooking(TenantScopedModel):
    """A booking request from the website. Staff confirm it, which creates the real appointment / booking / table."""
    KINDS = [("appointment", "Appointment"), ("resource", "Booking"), ("table", "Table reservation"), ("event", "Event enquiry")]
    STATUS = [("new", "New"), ("confirmed", "Confirmed"), ("declined", "Declined"), ("cancelled", "Cancelled")]
    number = models.CharField(max_length=20, blank=True)
    kind = models.CharField(max_length=12, choices=KINDS)
    status = models.CharField(max_length=10, choices=STATUS, default="new")
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    item_id = models.PositiveIntegerField(null=True, blank=True, help_text="Service or resource chosen.")
    item_name = models.CharField(max_length=200, blank=True)
    date = models.DateField()
    time = models.TimeField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    guests = models.PositiveSmallIntegerField(default=1)
    notes = models.TextField(blank=True)
    source = models.CharField(max_length=120, blank=True)
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    linked = models.CharField(max_length=40, blank=True, help_text="What it became, e.g. booking:12 or reservation:4.")
    reply = models.CharField(max_length=255, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["company", "status"])]

    def __str__(self):
        return self.number or f"Request {self.pk}"


# ------------------------------------------------------------------ website kit (platform admin builds client sites)

class WebsiteKit(TenantScopedModel):
    """Everything a client's own website (WordPress / HTML / Python) needs to talk to BookPilot.
    public_id is safe to put in page source; api_key is only for server-to-server calls."""
    public_id = models.SlugField(max_length=60, unique=True)
    api_key = models.CharField(max_length=48, unique=True)
    allowed_origins = models.TextField(blank=True, help_text="Client website addresses, one per line.")
    connected_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_check = models.CharField(max_length=255, blank=True)
    last_check_ok = models.BooleanField(default=False)
    enquiry_enabled = models.BooleanField(default=True)
    accent_color = models.CharField(max_length=7, default="#0f766e")
    notes = models.TextField(blank=True, help_text="Admin notes: hosting, logins, domain…")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.public_id


class SiteDesign(TenantScopedModel):
    """A ready-made website hosted by BookPilot for a business. Menu / services / rooms / jobs, offers and
    contact details come live from the business's own BookPilot data; the owner picks the look."""
    THEMES = [("fresh", "Fresh"), ("bold", "Bold"), ("elegant", "Elegant"), ("minimal", "Minimal")]
    FONTS = [("Inter", "Inter"), ("Poppins", "Poppins"), ("Playfair Display", "Playfair Display"),
             ("Cairo", "Cairo (Arabic)"), ("Lora", "Lora"), ("Montserrat", "Montserrat")]
    DOMAIN_STATUS = [("", "No own domain"), ("pending", "Waiting for DNS"), ("live", "Live")]

    PACKAGES = [("website", "Website"), ("shop", "E-commerce website")]
    enabled = models.BooleanField(default=False, help_text="Website add-on switched on by the platform admin.")
    package = models.CharField(max_length=10, choices=PACKAGES, default="website",
                               help_text="Website: pages and products. E-commerce: adds the cart and website orders.")
    published = models.BooleanField(default=False)
    theme = models.CharField(max_length=12, choices=THEMES, default="fresh")
    font = models.CharField(max_length=30, choices=FONTS, default="Poppins")
    primary_color = models.CharField(max_length=7, default="#0f766e")
    accent_color = models.CharField(max_length=7, default="#f59e0b")
    logo = models.ImageField(upload_to="site_logos/", blank=True, null=True, help_text="Leave empty to use the company logo.",
                             validators=[validate_upload_file])
    hero_image = models.ImageField(upload_to="site_heroes/", blank=True, null=True, validators=[validate_upload_file])
    hero_title = models.CharField(max_length=150, blank=True)
    hero_subtitle = models.CharField(max_length=255, blank=True)
    about = models.TextField(blank=True)
    opening_hours = models.TextField(blank=True, help_text="One line per day or range, e.g. Sat–Thu 10am–11pm")
    map_url = models.URLField(blank=True, help_text="Google Maps link")
    whatsapp = models.CharField(max_length=30, blank=True)
    instagram = models.CharField(max_length=120, blank=True)
    facebook = models.CharField(max_length=120, blank=True)
    tiktok = models.CharField(max_length=120, blank=True)
    show_catalogue = models.BooleanField(default=True)
    show_offers = models.BooleanField(default=True)
    show_booking = models.BooleanField(default=True)
    show_careers = models.BooleanField(default=True)
    show_contact = models.BooleanField(default=True)
    language = models.CharField(max_length=10, default="en", help_text="Main language of the website.")
    extra_languages = models.CharField(max_length=120, blank=True,
                                       help_text="Other languages visitors can switch to, comma separated codes.")
    # platform admin only
    custom_domain = models.CharField(max_length=253, blank=True, null=True, unique=True)
    domain_status = models.CharField(max_length=10, choices=DOMAIN_STATUS, blank=True, default="")
    custom_css = models.TextField(blank=True)
    custom_html = models.TextField(blank=True, help_text="Extra section shown above the contact section.")
    # online shop (shops that sell products: computer, mobile, perfume…; restaurants use their own ordering)
    shop_enabled = models.BooleanField(default=False)
    shop_paused = models.BooleanField(default=False)
    shop_pickup = models.BooleanField(default=True)
    shop_delivery = models.BooleanField(default=True)
    shop_delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shop_free_delivery_over = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shop_minimum = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shop_note = models.CharField(max_length=255, blank=True)
    shop_coupons = models.BooleanField(default=True)
    shop_online_payment = models.BooleanField(default=True)
    shop_reviews = models.BooleanField(default=True)
    # platform admin: custom design (Bootstrap / own HTML) around the live BookPilot shop
    custom_head = models.TextField(blank=True, help_text="Extra <head> code: Bootstrap / font links, Google Analytics, pixel.")
    custom_header = models.TextField(blank=True, help_text="Replaces the standard header. Placeholders like [[menu]].")
    custom_footer = models.TextField(blank=True, help_text="Replaces the standard footer.")
    custom_home = models.TextField(blank=True, help_text="Replaces the standard home page. Placeholders like [[products]].")
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Website · {self.company_id}"


class SitePage(TenantScopedModel):
    """An extra page of the hosted website (About, Warranty, Delivery & returns…), written by the owner."""
    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80)
    body = models.TextField(blank=True, help_text="Text or simple HTML. Scripts are removed.")
    show_in_menu = models.BooleanField(default=True)
    published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "title"]
        unique_together = ("company", "slug")

    def __str__(self):
        return self.title


class ShopOrder(TenantScopedModel):
    """An order a customer placed in a shop's website cart. Staff confirm it, pack / send it and make the bill
    (stock goes out then), or reject it with a reason. Prices always come from BookPilot."""
    MODES = [("pickup", _l("Pickup")), ("delivery", _l("Delivery"))]
    STATUS = [("new", _l("New")), ("confirmed", _l("Confirmed")), ("ready", _l("Ready / on the way")),
              ("done", _l("Billed")), ("rejected", _l("Rejected")), ("cancelled", _l("Cancelled"))]
    number = models.CharField(max_length=20)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=STATUS, default="new")
    mode = models.CharField(max_length=10, choices=MODES, default="pickup")
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    customer_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    note = models.CharField(max_length=255, blank=True)
    source = models.CharField(max_length=120, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    coupon_code = models.CharField(max_length=30, blank=True)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    PAYMENT = [("cod", _l("Pay on delivery / pickup")), ("online", _l("Pay online"))]
    payment_method = models.CharField(max_length=10, choices=PAYMENT, default="cod")
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reject_reason = models.CharField(max_length=255, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["company", "status"])]

    def __str__(self):
        return f"{self.number} · {self.customer_name}"


class ShopOrderLine(models.Model):
    order = models.ForeignKey(ShopOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)


class MessPlan(TenantScopedModel):
    """A restaurant's monthly meal package ("mess"), e.g. Full mess — breakfast, lunch and dinner for QAR 450."""
    name = models.CharField(max_length=120)
    breakfast = models.BooleanField(default=True)
    lunch = models.BooleanField(default=True)
    dinner = models.BooleanField(default=True)
    monthly_fee = models.DecimalField(max_digits=12, decimal_places=2)
    leave_refund_per_day = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                                               help_text="Taken off the next bill for each mess-cut day. 0 = no refund.")
    min_leave_days = models.PositiveSmallIntegerField(default=3, help_text="Mess cut counts only when at least this many days in a row.")
    description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    product = models.ForeignKey("inventory.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def meals(self):
        return [m for m in ("breakfast", "lunch", "dinner") if getattr(self, m)]


class MessMember(TenantScopedModel):
    STATUS = [("active", "Active"), ("paused", "Paused"), ("ended", "Ended")]
    number = models.CharField(max_length=20)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="mess_memberships")
    plan = models.ForeignKey(MessPlan, on_delete=models.PROTECT, related_name="members")
    monthly_fee = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                      help_text="Leave empty to use the plan's fee.")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=STATUS, default="active")
    notes = models.CharField(max_length=255, blank=True, help_text="Room, company, food preference…")
    # meals carried to the member instead of eaten at the shop, e.g. "lunch" or "lunch,dinner"
    delivery_meals = models.CharField(max_length=40, blank=True)
    delivery_address = models.CharField(max_length=255, blank=True)
    # a second number to reach the member (office, room-mate, family); the main one is customer.phone
    alt_phone = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="unique_mess_member_number")]

    def delivered(self):
        return [m for m in (self.delivery_meals or "").split(",") if m]

    def delivers(self, meal):
        return meal in self.delivered()

    def __str__(self):
        return f"{self.number} · {self.customer.name}"

    @property
    def fee(self):
        return self.monthly_fee if self.monthly_fee is not None else self.plan.monthly_fee


class MessLeave(TenantScopedModel):
    """Mess cut: days the member won't eat (travel, vacation). Refunded on the next bill if the plan allows."""
    member = models.ForeignKey(MessMember, on_delete=models.CASCADE, related_name="leaves")
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-from_date"]

    @property
    def days(self):
        return (self.to_date - self.from_date).days + 1


class MessMeal(TenantScopedModel):
    MEALS = [("breakfast", "Breakfast"), ("lunch", "Lunch"), ("dinner", "Dinner")]
    MODES = [("dine_in", "Ate at the shop"), ("delivery", "Delivered")]
    member = models.ForeignKey(MessMember, on_delete=models.CASCADE, related_name="meals")
    date = models.DateField()
    meal = models.CharField(max_length=10, choices=MEALS)
    mode = models.CharField(max_length=8, choices=MODES, default="dine_in")
    served_at = models.DateTimeField(auto_now_add=True)
    served_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "meal"]
        constraints = [models.UniqueConstraint(fields=["member", "date", "meal"], name="one_mess_meal_per_slot")]


class MessCharge(TenantScopedModel):
    member = models.ForeignKey(MessMember, on_delete=models.PROTECT, related_name="charges")
    period = models.CharField(max_length=7)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    leave_days = models.PositiveSmallIntegerField(default=0)
    refund = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    extras = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period"]
        constraints = [models.UniqueConstraint(fields=["member", "period"], name="one_mess_bill_per_month")]


class MessMenu(TenantScopedModel):
    """What a plan serves on each weekday and meal, e.g. Friday lunch: "Chicken biryani, raita"."""
    plan = models.ForeignKey(MessPlan, on_delete=models.CASCADE, related_name="menu")
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday
    meal = models.CharField(max_length=10, choices=MessMeal.MEALS)
    items = models.CharField(max_length=255)

    class Meta:
        ordering = ["weekday", "meal"]
        constraints = [models.UniqueConstraint(fields=["plan", "weekday", "meal"], name="one_mess_menu_per_slot")]


class MessExtraItem(TenantScopedModel):
    """Something a member can take on top of the plan (chicken, egg, juice) and pay for on the monthly bill."""
    name = models.CharField(max_length=120)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="unique_mess_extra_item")]

    def __str__(self):
        return self.name


class MessExtra(TenantScopedModel):
    """An extra given to a member; billed on the member's next mess bill (or on its own with "bill extras now")."""
    member = models.ForeignKey(MessMember, on_delete=models.PROTECT, related_name="extras")
    item = models.ForeignKey(MessExtraItem, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    date = models.DateField()
    meal = models.CharField(max_length=10, choices=MessMeal.MEALS, blank=True)
    name = models.CharField(max_length=120)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    added_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def total(self):
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))


class SampleRecord(TenantScopedModel):
    """One row per object the sample kit created (products, services, customers…), so it can be removed in one click."""
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=("company", "content_type"))]


class CustomerReminder(TenantScopedModel):
    """A WhatsApp reminder the business sent a customer (revisit, membership ending…), so it isn't sent twice."""
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="reminders")
    kind = models.CharField(max_length=20)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=("company", "customer", "sent_at"))]


class NearExpiryRule(TenantScopedModel):
    """Sell stock that expires soon at a discount: while an item's first-to-go batch expires within `days`,
    its price drops by `percent` in billing (POS and invoices)."""
    enabled = models.BooleanField(default=False)
    days = models.PositiveIntegerField(default=30)
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("20"))
    updated_at = models.DateTimeField(auto_now=True)


class RefillSubscription(TenantScopedModel):
    """A customer who buys the same item again and again (protein tub, monthly medicine): the shop sees who is
    due, reminds them on WhatsApp and makes the bill in one tap."""
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="refills")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField(default=1)
    every_days = models.PositiveIntegerField(default=30)
    next_date = models.DateField()
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    delivery = models.BooleanField(default=False)
    note = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    last_invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["next_date"]
        indexes = [models.Index(fields=("company", "is_active", "next_date"))]

    def __str__(self):
        return f"{self.customer} · {self.product}"


class ProductPhoto(TenantScopedModel):
    """Extra photos of a product for the website gallery (the product's own image stays the main one)."""
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="product_photos/", validators=[validate_upload_file])
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]


class ProductReview(TenantScopedModel):
    """A customer review from the website; shown after the shop approves it."""
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, related_name="reviews")
    name = models.CharField(max_length=80)
    rating = models.PositiveSmallIntegerField(default=5)
    text = models.TextField(max_length=2000, blank=True)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=("company", "product", "is_approved"))]


# ----------------------------------------------------------------- van sales

class VanRoute(TenantScopedModel):
    """A delivery line: the shops a driver visits, in order, on the days it runs."""
    DAYS = [("0", _l("Mon")), ("1", _l("Tue")), ("2", _l("Wed")), ("3", _l("Thu")), ("4", _l("Fri")), ("5", _l("Sat")),
            ("6", _l("Sun"))]
    name = models.CharField(max_length=120, help_text="e.g. Monday line – Thamarassery")
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+", help_text="Usual driver (each driver has their own login).")
    days = models.CharField(max_length=20, blank=True, help_text="Weekdays it runs, e.g. 0,3 (Mon, Thu). Empty = any day.")
    notes = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def day_list(self):
        return [d for d in self.days.split(",") if d]

    def runs_on(self, day):
        return not self.day_list() or str(day.weekday()) in self.day_list()


class VanRouteStop(models.Model):
    route = models.ForeignKey(VanRoute, on_delete=models.CASCADE, related_name="stops")
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        unique_together = ("route", "customer")


class VanTrip(TenantScopedModel):
    """One day's run of a van: stock loaded in the morning, bills and collections on the line,
    stock and cash handed back in the evening."""
    STATUS = [("loading", _l("Loading")), ("out", _l("On the line")), ("closed", _l("Settled"))]
    route = models.ForeignKey(VanRoute, null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    date = models.DateField()
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, related_name="+",
                                  help_text="Stock goes out of (and comes back to) this branch.")
    status = models.CharField(max_length=10, choices=STATUS, default="loading")
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    cash_handed = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    vehicle_plate = models.CharField(max_length=30, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=("company", "date"))]


class VanTripLoad(models.Model):
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="loads")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    loaded = models.DecimalField(max_digits=12, decimal_places=3)
    returned = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    LOSS_REASONS = [("spoilage", "Spoilage"), ("damage", "Damaged"), ("missing", "Unexplained shortage"), ("other", "Other")]
    loss_reason = models.CharField(max_length=12, choices=LOSS_REASONS, blank=True)

    class Meta:
        unique_together = ("trip", "product")


class VanTripSale(models.Model):
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="sales")
    invoice = models.OneToOneField("sales.SalesInvoice", on_delete=models.CASCADE, related_name="van_sale")
    receiver_name = models.CharField(max_length=150, blank=True)
    delivery_signature = models.TextField(blank=True, editable=False)
    delivered_at = models.DateTimeField(null=True, blank=True)
    paid_now = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    method = models.CharField(max_length=10, default="cash")
    created_at = models.DateTimeField(auto_now_add=True)


class VanTripCollection(models.Model):
    """Old dues a shop paid to the driver on the line."""
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="collections")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=10, default="cash")
    receipts = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class VanSettings(TenantScopedModel):
    block_overdue_days = models.PositiveSmallIntegerField(
        default=0, help_text="Stop new credit for a shop with a bill overdue by more than this many days. 0 = off.")
    notify_owner = models.BooleanField(default=True, help_text="Send the owner a summary when a trip is settled.")

    class Meta:
        unique_together = ("company",)

    @classmethod
    def load(cls, company):
        return cls.objects.filter(company=company).first() or cls.objects.create(company=company)


class VanTripExpense(models.Model):
    """Money the driver spent on the line (fuel, food, toll…), paid from the cash collected."""
    KINDS = [("fuel", _l("Fuel")), ("food", _l("Food")), ("toll", _l("Toll / parking")), ("repair", _l("Vehicle repair")),
             ("other", _l("Other"))]
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="expenses")
    kind = models.CharField(max_length=10, choices=KINDS, default="fuel")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    photo = models.ImageField(upload_to="van/expenses/%Y/%m/", blank=True, validators=[validate_upload_file])
    expense = models.OneToOneField("expenses.Expense", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class VanTripReturn(models.Model):
    """Goods a shop gave back on the line: good ones go back in the van, damaged ones are written off."""
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="returns")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, help_text="Pieces")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    good = models.BooleanField(default=True)
    sales_return = models.ForeignKey("sales.SalesReturn", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class VanOrder(TenantScopedModel):
    """What a shop wants on the next visit."""
    STATUS = [("open", _l("Open")), ("billed", _l("Billed")), ("cancelled", _l("Cancelled"))]
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey("inventory.Product", on_delete=models.CASCADE, related_name="+")
    pack = models.ForeignKey("inventory.ProductPack", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, help_text="In the pack's unit (or pieces).")
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="open")
    trip = models.ForeignKey(VanTrip, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_taken")
    invoice = models.ForeignKey("sales.SalesInvoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def pieces(self):
        return self.quantity * (self.pack.factor if self.pack else 1)


class VanSyncOp(models.Model):
    """One action the driver's phone sent (maybe after being offline). The id comes from the phone, so sending
    the same action twice never bills twice."""
    trip = models.ForeignKey(VanTrip, on_delete=models.CASCADE, related_name="sync_ops")
    uid = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=12)
    ok = models.BooleanField(default=False)
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
