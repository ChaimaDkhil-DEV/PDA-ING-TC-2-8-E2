"""Modèles du plan (dossier de conception, figure 2).

Seules les tables utiles à l'affichage du plan (US3) et au simulateur (US2) sont
présentes. Les autres viendront avec leurs stories.
"""
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Parking(models.Model):
    code = models.CharField(max_length=30, unique=True)
    nom = models.CharField(max_length=100)
    actif = models.BooleanField(default=False)
    importe_le = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'parking'
        constraints = [
            models.UniqueConstraint(
                fields=['actif'], condition=Q(actif=True), name='un_seul_parking_actif'
            ),
        ]

    def __str__(self):
        return self.nom

    @classmethod
    def en_service(cls):
        """Le parking actif (un seul possible), ou None si aucun plan n'est importé."""
        return cls.objects.filter(actif=True).first()


class Niveau(models.Model):
    parking = models.ForeignKey(Parking, on_delete=models.CASCADE, related_name='niveaux')
    numero = models.IntegerField()
    libelle = models.CharField(max_length=50)

    class Meta:
        db_table = 'niveau'
        ordering = ['numero']
        constraints = [
            models.UniqueConstraint(fields=['parking', 'numero'], name='niveau_unique_par_parking'),
        ]

    def __str__(self):
        return self.libelle


class Zone(models.Model):
    parking = models.ForeignKey(Parking, on_delete=models.CASCADE, related_name='zones')
    nom = models.CharField(max_length=50)

    class Meta:
        db_table = 'zone'

    def __str__(self):
        return self.nom


class Noeud(models.Model):
    class Type(models.TextChoices):
        ENTREE = 'ENTREE', 'Entrée'
        ALLEE = 'ALLEE', 'Allée'
        PLACE = 'PLACE', 'Place'

    niveau = models.ForeignKey(Niveau, on_delete=models.CASCADE, related_name='noeuds')
    code = models.CharField(max_length=20)
    type = models.CharField(max_length=10, choices=Type.choices)
    x = models.FloatField()
    y = models.FloatField()

    class Meta:
        db_table = 'noeud'
        constraints = [
            models.UniqueConstraint(fields=['niveau', 'code'], name='noeud_unique_par_niveau'),
        ]

    def __str__(self):
        return self.code


class Arc(models.Model):
    source = models.ForeignKey(Noeud, on_delete=models.CASCADE, related_name='arcs_sortants')
    cible = models.ForeignKey(Noeud, on_delete=models.CASCADE, related_name='arcs_entrants')
    longueur_m = models.FloatField()

    class Meta:
        db_table = 'arc'
        constraints = [
            models.UniqueConstraint(fields=['source', 'cible'], name='arc_unique'),
            models.CheckConstraint(condition=~Q(source=F('cible')), name='arc_sans_boucle'),
            models.CheckConstraint(condition=Q(longueur_m__gt=0), name='arc_longueur_positive'),
        ]

    def __str__(self):
        return f'{self.source} -> {self.cible}'


class Place(models.Model):
    class TypePlace(models.TextChoices):
        STANDARD = 'STANDARD', 'Standard'
        PMR = 'PMR', 'PMR'
        ELECTRIQUE = 'ELECTRIQUE', 'Électrique'

    class Etat(models.TextChoices):
        LIBRE = 'LIBRE', 'Libre'
        OCCUPEE = 'OCCUPEE', 'Occupée'
        INCONNU = 'INCONNU', 'État inconnu'

    # Affichage seulement : en base, « hors service » est un indicateur séparé.
    HORS_SERVICE = 'HORS_SERVICE'
    LIBELLES = {**dict(Etat.choices), HORS_SERVICE: 'Hors service'}

    noeud = models.OneToOneField(
        Noeud, on_delete=models.CASCADE, primary_key=True, related_name='place'
    )
    zone = models.ForeignKey(
        Zone, on_delete=models.SET_NULL, null=True, blank=True, related_name='places'
    )
    type_place = models.CharField(
        max_length=10, choices=TypePlace.choices, default=TypePlace.STANDARD
    )
    hors_service = models.BooleanField(default=False)
    etat = models.CharField(max_length=10, choices=Etat.choices, default=Etat.INCONNU)
    dernier_signal = models.DateTimeField(null=True, blank=True)
    carte = models.CharField(
        max_length=30, default='SIM-01', help_text='Carte qui surveille la place (US2)'
    )

    class Meta:
        db_table = 'place'

    def __str__(self):
        return self.noeud.code

    @property
    def etat_affiche(self):
        """État montré au conducteur : hors service l'emporte sur le capteur."""
        return self.HORS_SERVICE if self.hors_service else self.etat

    def changer_etat(self, etat):
        """Seul point de modification de l'état (encapsulation, section 3)."""
        if etat not in self.Etat.values:
            raise ValueError(f'État de place inconnu : {etat}')
        self.etat = etat
        self.dernier_signal = timezone.now()
        self.save(update_fields=['etat', 'dernier_signal'])


class Stationnement(models.Model):
    """Un séjour sur une place. Sans date de fin, la voiture est encore là (US2)."""

    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name='stationnements')
    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'stationnement'
        ordering = ['-debut']
        constraints = [
            models.UniqueConstraint(
                fields=['place'], condition=Q(fin__isnull=True), name='un_seul_sejour_ouvert'
            ),
        ]

    def __str__(self):
        return f'{self.place} depuis {self.debut:%d/%m %H:%M}'
