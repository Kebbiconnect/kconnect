from django.db import models

class Zone(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return self.name


class LGA(models.Model):
    name = models.CharField(max_length=100)
    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name='lgas')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['name']
        verbose_name = 'LGA'
        verbose_name_plural = 'LGAs'
    
    def __str__(self):
        return f"{self.name} ({self.zone.name})"


class Ward(models.Model):
    name = models.CharField(max_length=200)
    lga = models.ForeignKey(LGA, on_delete=models.CASCADE, related_name='wards')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['lga__name', 'name']
    
    def __str__(self):
        return f"{self.name} ({self.lga.name})"


class RoleDefinition(models.Model):
    TIER_CHOICES = [
        ('STATE', 'State Executive'),
        ('ZONAL', 'Zonal Excos'),
        ('LGA', 'LGA Excos'),
        ('WARD', 'Ward Leaders'),
    ]
    
    title = models.CharField(max_length=200)
    tier = models.CharField(max_length=10, choices=TIER_CHOICES)
    description = models.TextField(blank=True)
    seat_number = models.PositiveIntegerField(help_text="Position number within tier (e.g., 1 for President)")
    # §32 Decision 4 (owner, 1 Dec 2026): an official role email is
    # stored separately from any holder's account email, blank by
    # default, and never pre-filled from a user record. Public profiles
    # show it only when set; otherwise they show "Contact KPN".
    official_email = models.EmailField(max_length=254, blank=True, default='', db_default='')
    
    class Meta:
        ordering = ['tier', 'seat_number']
        unique_together = ['tier', 'title']

    @property
    def canonical_title(self):
        """Display title: legacy stored titles resolve to the canonical
        constitutional name (see leadership.roles.ROLE_ALIASES). The
        stored value itself is never rewritten."""
        from .roles import canonical_role_title
        return canonical_role_title(self.title)

    def __str__(self):
        return f"{self.canonical_title} ({self.get_tier_display()})"
