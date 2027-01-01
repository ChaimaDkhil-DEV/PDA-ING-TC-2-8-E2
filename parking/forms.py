from django import forms

DEBIT_MAX = 120


class CommandeForm(forms.Form):
    """Contrôle la commande envoyée par la console."""

    action = forms.ChoiceField(
        choices=[
            ('DEMARRER', 'Démarrer'),
            ('ARRETER', 'Arrêter'),
            ('REINITIALISER', 'Réinitialiser'),
        ]
    )
    debit_arrivees = forms.IntegerField(
        label="Débit d'arrivées", min_value=0, max_value=DEBIT_MAX, required=False
    )
    debit_departs = forms.IntegerField(
        label='Débit de départs', min_value=0, max_value=DEBIT_MAX, required=False
    )

    def clean(self):
        donnees = super().clean()
        if donnees.get('action') == 'DEMARRER':
            for champ in ('debit_arrivees', 'debit_departs'):
                if champ not in self.errors and donnees.get(champ) is None:
                    self.add_error(champ, 'Ce débit est obligatoire pour démarrer.')
        return donnees
