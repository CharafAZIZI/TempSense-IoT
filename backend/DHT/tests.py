import csv
import io
from datetime import datetime, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import ConfigurationSeuils, Dht11, Incident, Operateur

FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
MOT_DE_PASSE = "motdepasse-test"
MOT_DE_PASSE_FORT = "MotDePasse!2026"


def creer_operateur(username, role, telephone="0600000000"):
    user = User.objects.create_user(
        username=username,
        password=MOT_DE_PASSE,
        first_name=username.capitalize(),
        last_name="Test",
    )
    return user, Operateur.objects.create(
        user=user, role=role, telephone=telephone
    )


def creer_mesure(temperature=5, humidity=50, date=None):
    mesure = Dht11.objects.create(temperature=temperature, humidity=humidity)
    if date is not None:
        Dht11.objects.filter(pk=mesure.pk).update(date=date)
        mesure.refresh_from_db()
    return mesure


class IncidentModelTests(TestCase):
    def test_creation_et_cloture(self):
        debut = timezone.now()
        i = Incident.objects.create(
            debut=debut, temperature_min=9, temperature_max=9
        )
        self.assertTrue(i.en_cours)
        self.assertFalse(i.ack1)
        self.assertIsNone(i.fin)

        fin = debut + timedelta(minutes=60)
        i.cloturer(fin)
        i.refresh_from_db()
        self.assertFalse(i.en_cours)
        self.assertEqual(i.fin, fin)
        self.assertEqual(i.duree, timedelta(minutes=60))

    def test_cloture_idempotente(self):
        debut = timezone.now()
        i = Incident.objects.create(
            debut=debut, temperature_min=9, temperature_max=9
        )
        fin = debut + timedelta(minutes=10)
        i.cloturer(fin)
        # Un second appel ne doit rien modifier
        i.cloturer(fin + timedelta(minutes=10))
        i.refresh_from_db()
        self.assertEqual(i.fin, fin)
        self.assertEqual(i.duree, timedelta(minutes=10))

    def test_un_seul_incident_ouvert_possible(self):
        Incident.objects.create(
            debut=timezone.now(), temperature_min=9, temperature_max=9
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Incident.objects.create(
                    debut=timezone.now(),
                    temperature_min=10,
                    temperature_max=10,
                )

    def test_nouvel_incident_possible_apres_cloture(self):
        premier = Incident.objects.create(
            debut=timezone.now(), temperature_min=9, temperature_max=9
        )
        premier.cloturer(timezone.now())
        second = Incident.objects.create(
            debut=timezone.now(), temperature_min=10, temperature_max=10
        )
        self.assertTrue(second.en_cours)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)


class DetectionIncidentTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def envoyer(self, temperature, humidity=50):
        return self.client.post(
            "/api/post",
            {"temperature": temperature, "humidity": humidity},
            format="json",
        )

    def test_sequence_validation_tp(self):
        # 5 °C : aucun incident
        self.assertEqual(self.envoyer(5).status_code, 201)
        self.assertEqual(Incident.objects.count(), 0)

        # 9 °C : ouverture min=max=9
        self.envoyer(9)
        i = Incident.objects.get(en_cours=True)
        self.assertEqual((i.temperature_min, i.temperature_max), (9, 9))

        # 11 °C : même incident, max=11
        self.envoyer(11)
        self.assertEqual(Incident.objects.count(), 1)
        i.refresh_from_db()
        self.assertEqual((i.temperature_min, i.temperature_max), (9, 11))

        # 1 °C : même incident, min=1
        self.envoyer(1)
        i.refresh_from_db()
        self.assertEqual((i.temperature_min, i.temperature_max), (1, 11))
        self.assertTrue(i.en_cours)

        # 6 °C : clôture, durée = fin - début
        self.envoyer(6)
        i.refresh_from_db()
        self.assertFalse(i.en_cours)
        self.assertIsNotNone(i.fin)
        self.assertEqual(i.duree, i.fin - i.debut)

        # 2 puis 8 °C : aucun nouvel incident (bornes incluses)
        self.envoyer(2)
        self.envoyer(8)
        self.assertEqual(Incident.objects.count(), 1)

        # 9 °C : nouvel incident ouvert
        self.envoyer(9)
        self.assertEqual(Incident.objects.count(), 2)
        self.assertEqual(Incident.objects.filter(en_cours=True).count(), 1)

    def test_mesure_nulle_sans_effet(self):
        self.envoyer(9)
        incident = Incident.objects.get()
        avant = (
            incident.temperature_min,
            incident.temperature_max,
            incident.en_cours,
        )
        self.client.post(
            "/api/post",
            {"temperature": None, "humidity": 50},
            format="json",
        )
        incident.refresh_from_db()
        apres = (
            incident.temperature_min,
            incident.temperature_max,
            incident.en_cours,
        )
        self.assertEqual(avant, apres)

    def test_humidite_hors_plage_avec_seuils_par_defaut(self):
        # Les seuils d'humidité par défaut sont 0–100 : aucune anomalie.
        self.envoyer(5, humidity=1)
        self.assertEqual(Incident.objects.count(), 0)
        self.envoyer(5, humidity=99)
        self.assertEqual(Incident.objects.count(), 0)

    def test_api_post_accessible_sans_authentification(self):
        response = self.envoyer(5)
        self.assertEqual(response.status_code, 201)


class ValidationMesuresTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def envoyer(self, temperature=5, humidity=50):
        return self.client.post(
            "/api/post",
            {"temperature": temperature, "humidity": humidity},
            format="json",
        )

    def test_temperature_aberrante_refusee(self):
        self.assertEqual(self.envoyer(temperature=81).status_code, 400)
        self.assertEqual(self.envoyer(temperature=-41).status_code, 400)
        self.assertEqual(Dht11.objects.count(), 0)

    def test_humidite_aberrante_refusee(self):
        self.assertEqual(self.envoyer(humidity=101).status_code, 400)
        self.assertEqual(self.envoyer(humidity=-1).status_code, 400)
        self.assertEqual(Dht11.objects.count(), 0)

    def test_valeurs_nulles_acceptees(self):
        self.assertEqual(self.envoyer(temperature=None).status_code, 201)
        self.assertEqual(self.envoyer(humidity=None).status_code, 201)

    def test_valeur_non_numerique_refusee(self):
        self.assertEqual(self.envoyer(temperature="chaud").status_code, 400)
        self.assertEqual(Dht11.objects.count(), 0)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class AuthentificationTests(TestCase):
    def setUp(self):
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)

    def test_dashboard_protege(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_login_et_logout(self):
        response = self.client.post(
            "/login/", {"username": "tech", "password": MOT_DE_PASSE}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")

        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 302)
        self.assertEqual(dashboard.url, "/tech/")

        espace = self.client.get("/tech/")
        self.assertEqual(espace.status_code, 200)
        self.assertContains(espace, "Bonjour")
        self.assertContains(espace, "Technicien")

        logout = self.client.post("/logout/")
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_utilisateur_sans_profil_403(self):
        User.objects.create_user(
            username="sansprofil", password=MOT_DE_PASSE
        )
        self.client.login(username="sansprofil", password=MOT_DE_PASSE)
        self.assertEqual(self.client.get("/").status_code, 403)
        self.assertEqual(self.client.get("/incidents/").status_code, 403)

        incident = Incident.objects.create(
            debut=timezone.now(), temperature_min=9, temperature_max=9
        )
        response = self.client.post(
            reverse("ack", args=[incident.pk]), {"message": "test"}
        )
        self.assertEqual(response.status_code, 403)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class RoleAccessTests(TestCase):
    def setUp(self):
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.manager, _ = creer_operateur("manager", Operateur.Role.MANAGER)
        self.ceo, _ = creer_operateur("ceo", Operateur.Role.CEO)
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)

    def test_redirection_apres_connexion_par_role(self):
        attendu = {
            self.tech: "/tech/",
            self.manager: "/manager/",
            self.ceo: "/ceo/",
            self.admin: "/espace-admin/",
        }
        for utilisateur, destination in attendu.items():
            with self.subTest(role=utilisateur.username):
                self.client.force_login(utilisateur)
                response = self.client.get("/")
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, destination)
                self.assertEqual(
                    self.client.get(destination).status_code, 200
                )
                self.client.logout()

    def test_acces_croises_interdits(self):
        espaces = {
            Operateur.Role.TECH: "/tech/",
            Operateur.Role.MANAGER: "/manager/",
            Operateur.Role.CEO: "/ceo/",
            Operateur.Role.ADMIN: "/espace-admin/",
        }
        for utilisateur in (self.tech, self.manager, self.ceo, self.admin):
            profil = utilisateur.operateur
            with self.subTest(role=profil.role):
                self.client.force_login(utilisateur)
                for role, url in espaces.items():
                    if role == profil.role:
                        continue
                    self.assertEqual(
                        self.client.get(url).status_code,
                        403,
                        f"{profil.role} ne doit pas accéder à {url}",
                    )
                self.client.logout()

    def test_espaces_admin_reserves_a_admin(self):
        for url in (
            "/espace-admin/comptes/",
            "/espace-admin/seuils/",
            "/espace-admin/comptes/creer/",
        ):
            for utilisateur in (self.tech, self.manager, self.ceo):
                self.client.force_login(utilisateur)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.client.logout()
            self.client.force_login(self.admin)
            self.assertEqual(self.client.get(url).status_code, 200)
            self.client.logout()

    def test_admin_peut_consulter_incidents_et_export(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/incidents/").status_code, 200)
        self.assertEqual(
            self.client.get("/mesures/export/csv/").status_code, 200
        )

    def test_admin_ne_peut_pas_acquitter(self):
        incident = Incident.objects.create(
            debut=timezone.now(), temperature_min=9, temperature_max=9
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("ack", args=[incident.pk]), {"message": "test"}
        )
        self.assertEqual(response.status_code, 403)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class IncidentsEtAckTests(TestCase):
    def setUp(self):
        self.tech, self.p_tech = creer_operateur(
            "tech", Operateur.Role.TECH
        )
        self.manager, self.p_manager = creer_operateur(
            "manager", Operateur.Role.MANAGER
        )
        self.ceo, self.p_ceo = creer_operateur("ceo", Operateur.Role.CEO)
        self.incident = Incident.objects.create(
            debut=timezone.now(),
            temperature_min=9,
            temperature_max=11,
        )

    def test_page_incidents_et_compteurs(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/incidents/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "En cours")
        self.assertContains(response, "Technical Fridge Manager")
        self.assertEqual(response.context["seuils"].temperature_min, 2.0)
        self.assertEqual(response.context["seuils"].temperature_max, 8.0)
        self.assertEqual(response.context["nb_ouverts"], 1)
        self.assertEqual(response.context["nb_clotures"], 0)

        self.incident.cloturer(timezone.now())
        response = self.client.get("/incidents/")
        self.assertContains(response, "Clôturé")
        self.assertEqual(response.context["nb_ouverts"], 0)
        self.assertEqual(response.context["nb_clotures"], 1)

    def test_ack_independant_par_role(self):
        fin_initiale = self.incident.fin

        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.post(
            reverse("ack", args=[self.incident.pk]),
            {"message": "Intervention prévue"},
        )
        self.assertRedirects(response, "/incidents/")
        self.incident.refresh_from_db()
        self.assertTrue(self.incident.ack1)
        self.assertFalse(self.incident.ack2)
        self.assertFalse(self.incident.ack3)
        self.assertEqual(self.incident.message1, "Intervention prévue")
        self.assertEqual(self.incident.message2, "")
        self.assertEqual(self.incident.message3, "")
        self.assertEqual(self.incident.fin, fin_initiale)

        self.client.login(username="manager", password=MOT_DE_PASSE)
        self.client.post(
            reverse("ack", args=[self.incident.pk]),
            {"message": "Manager avisé"},
        )
        self.client.login(username="ceo", password=MOT_DE_PASSE)
        self.client.post(
            reverse("ack", args=[self.incident.pk]),
            {"message": "CEO informé"},
        )
        self.incident.refresh_from_db()
        self.assertTrue(self.incident.ack1)
        self.assertTrue(self.incident.ack2)
        self.assertTrue(self.incident.ack3)
        self.assertEqual(self.incident.message1, "Intervention prévue")
        self.assertEqual(self.incident.message2, "Manager avisé")
        self.assertEqual(self.incident.message3, "CEO informé")
        self.assertEqual(self.incident.fin, fin_initiale)

    def test_second_ack_refuse_cote_serveur(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        url = reverse("ack", args=[self.incident.pk])
        self.client.post(url, {"message": "Premier message"})
        response = self.client.post(url, {"message": "Message modifié"})
        self.assertEqual(response.status_code, 403)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.message1, "Premier message")

    def test_ack_refuse_get(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get(reverse("ack", args=[self.incident.pk]))
        self.assertEqual(response.status_code, 405)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SecuriteLectureApiTests(TestCase):
    def setUp(self):
        self.user, _ = creer_operateur("tech", Operateur.Role.TECH)
        Dht11.objects.create(temperature=5, humidity=50)

    def test_api_get_refuse_anonyme(self):
        response = self.client.get("/api/get")
        self.assertIn(response.status_code, (401, 403))

    def test_api_get_accessible_authentifie(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/api/get")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["data"]), 1)

    def test_api_latest_refuse_anonyme(self):
        response = self.client.get("/api/latest")
        self.assertIn(response.status_code, (401, 403))

    def test_api_latest_accessible_authentifie(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/api/latest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["temperature"], 5)

    def test_api_latest_sans_donnee(self):
        Dht11.objects.all().delete()
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/api/latest")
        self.assertEqual(response.status_code, 404)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class ApiPaginationEtFiltresTests(TestCase):
    def setUp(self):
        self.user, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.client.login(username="tech", password=MOT_DE_PASSE)
        for i in range(205):
            Dht11.objects.create(temperature=5, humidity=50)

    def test_limite_par_defaut(self):
        response = self.client.get("/api/get")
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["count"], 205)
        self.assertEqual(len(data["data"]), 200)
        self.assertEqual(data["limit"], 200)
        self.assertEqual(data["offset"], 0)

    def test_limite_plafonnee(self):
        response = self.client.get("/api/get?limit=5000")
        data = response.json()
        self.assertEqual(data["limit"], 1000)
        self.assertEqual(len(data["data"]), 205)

    def test_offset(self):
        response = self.client.get("/api/get?limit=10&offset=5")
        data = response.json()
        self.assertEqual(len(data["data"]), 10)
        self.assertEqual(data["offset"], 5)
        tous = list(
            Dht11.objects.order_by("-date").values_list("id", flat=True)
        )
        self.assertEqual(
            [item["id"] for item in data["data"]], tous[5:15]
        )

    def test_parametres_invalides(self):
        response = self.client.get("/api/get?limit=abc&offset=xyz")
        data = response.json()
        self.assertEqual(data["limit"], 200)
        self.assertEqual(data["offset"], 0)

    def test_filtres_dates(self):
        Dht11.objects.all().delete()
        dates = [
            timezone.make_aware(datetime(2026, 1, 1, 12)),
            timezone.make_aware(datetime(2026, 1, 2, 12)),
            timezone.make_aware(datetime(2026, 1, 3, 12)),
        ]
        for date in dates:
            creer_mesure(temperature=5, humidity=50, date=date)

        response = self.client.get(
            "/api/get?date_debut=2026-01-02&date_fin=2026-01-02"
        )
        data = response.json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(len(data["data"]), 1)

        response = self.client.get("/api/get?date_debut=2026-01-02")
        self.assertEqual(response.json()["count"], 2)

        response = self.client.get("/api/get?date_fin=2026-01-02")
        self.assertEqual(response.json()["count"], 2)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class ExportCsvTests(TestCase):
    def setUp(self):
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.manager, _ = creer_operateur(
            "manager", Operateur.Role.MANAGER
        )
        self.ceo, _ = creer_operateur("ceo", Operateur.Role.CEO)
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)
        creer_mesure(
            temperature=4.5,
            humidity=55,
            date=timezone.make_aware(datetime(2026, 1, 1, 10, 30)),
        )
        creer_mesure(
            temperature=7.5,
            humidity=65,
            date=timezone.make_aware(datetime(2026, 1, 2, 11, 45)),
        )

    def _lire_csv(self, response):
        contenu = response.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(contenu)))

    def test_export_protege(self):
        response = self.client.get("/mesures/export/csv/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_export_disponible_pour_les_quatre_roles(self):
        for utilisateur in (self.tech, self.manager, self.ceo, self.admin):
            with self.subTest(role=utilisateur.username):
                self.client.force_login(utilisateur)
                response = self.client.get("/mesures/export/csv/")
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/csv", response["Content-Type"])
                self.assertIn(
                    "attachment;",
                    response["Content-Disposition"],
                )
                self.assertRegex(
                    response["Content-Disposition"],
                    r"mesures_\d{4}-\d{2}-\d{2}_\d{6}\.csv",
                )
                self.client.logout()

    def test_contenu_et_encodage(self):
        self.client.force_login(self.tech)
        response = self.client.get("/mesures/export/csv/")
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        lignes = self._lire_csv(response)
        self.assertEqual(
            lignes[0],
            ["ID", "Température (°C)", "Humidité (%)", "Date et heure"],
        )
        self.assertEqual(len(lignes), 3)
        self.assertEqual(lignes[1][1], "7.5")
        self.assertEqual(lignes[1][2], "65.0")
        self.assertTrue(lignes[1][3].startswith("2026-01-02"))

    def test_filtres_dates(self):
        self.client.force_login(self.tech)
        response = self.client.get(
            "/mesures/export/csv/?date_debut=2026-01-02"
        )
        lignes = self._lire_csv(response)
        self.assertEqual(len(lignes), 2)
        self.assertEqual(lignes[1][1], "7.5")

    def test_export_vide(self):
        self.client.force_login(self.tech)
        response = self.client.get(
            "/mesures/export/csv/?date_debut=2030-01-01"
        )
        lignes = self._lire_csv(response)
        self.assertEqual(len(lignes), 1)
        self.assertEqual(
            lignes[0],
            ["ID", "Température (°C)", "Humidité (%)", "Date et heure"],
        )


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class AdminComptesTests(TestCase):
    def setUp(self):
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)
        self.tech, self.p_tech = creer_operateur(
            "tech", Operateur.Role.TECH
        )
        self.client.force_login(self.admin)

    def _donnees_creation(self, **extra):
        donnees = {
            "username": "nouveau",
            "first_name": "Nouveau",
            "last_name": "Compte",
            "email": "nouveau@example.com",
            "telephone": "0612345678",
            "role": Operateur.Role.MANAGER,
            "password1": MOT_DE_PASSE_FORT,
            "password2": MOT_DE_PASSE_FORT,
        }
        donnees.update(extra)
        return donnees

    def test_creation_compte(self):
        response = self.client.post(
            "/espace-admin/comptes/creer/", self._donnees_creation()
        )
        self.assertRedirects(response, "/espace-admin/comptes/")
        utilisateur = User.objects.get(username="nouveau")
        self.assertEqual(utilisateur.first_name, "Nouveau")
        self.assertEqual(utilisateur.last_name, "Compte")
        self.assertEqual(utilisateur.email, "nouveau@example.com")
        self.assertEqual(utilisateur.operateur.role, Operateur.Role.MANAGER)
        self.assertEqual(utilisateur.operateur.telephone, "0612345678")
        self.assertTrue(utilisateur.check_password(MOT_DE_PASSE_FORT))

    def test_creation_refusee_si_informations_incompletes(self):
        for champ in ("first_name", "last_name"):
            with self.subTest(champ=champ):
                donnees = self._donnees_creation(
                    username=f"test-{champ}", **{champ: ""}
                )
                response = self.client.post(
                    "/espace-admin/comptes/creer/", donnees
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    User.objects.filter(username=f"test-{champ}").exists()
                )

    def test_creation_refusee_si_telephone_factice(self):
        for telephone in ("0000000000", "abc", "123"):
            with self.subTest(telephone=telephone):
                donnees = self._donnees_creation(
                    username=f"tel-{telephone}", telephone=telephone
                )
                response = self.client.post(
                    "/espace-admin/comptes/creer/", donnees
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    User.objects.filter(
                        username=f"tel-{telephone}"
                    ).exists()
                )

    def test_creation_refusee_si_utilisateur_existant(self):
        donnees = self._donnees_creation(username="tech")
        response = self.client.post(
            "/espace-admin/comptes/creer/", donnees
        )
        self.assertEqual(response.status_code, 200)

    def test_modification_compte(self):
        response = self.client.post(
            f"/espace-admin/comptes/{self.p_tech.pk}/modifier/",
            {
                "username": "tech-modifie",
                "first_name": "Technicien",
                "last_name": "Modifié",
                "email": "tech@example.com",
                "telephone": "0698765432",
                "role": Operateur.Role.CEO,
            },
        )
        self.assertRedirects(response, "/espace-admin/comptes/")
        self.tech.refresh_from_db()
        self.p_tech.refresh_from_db()
        self.assertEqual(self.tech.username, "tech-modifie")
        self.assertEqual(self.tech.first_name, "Technicien")
        self.assertEqual(self.tech.last_name, "Modifié")
        self.assertEqual(self.p_tech.telephone, "0698765432")
        self.assertEqual(self.p_tech.role, Operateur.Role.CEO)

    def test_reinitialisation_mot_de_passe(self):
        response = self.client.post(
            f"/espace-admin/comptes/{self.p_tech.pk}/mot-de-passe/",
            {
                "password1": "NouveauMotDePasse!2026",
                "password2": "NouveauMotDePasse!2026",
            },
        )
        self.assertRedirects(response, "/espace-admin/comptes/")
        self.tech.refresh_from_db()
        self.assertTrue(
            self.tech.check_password("NouveauMotDePasse!2026")
        )

    def test_activation_et_desactivation(self):
        self.client.post(
            f"/espace-admin/comptes/{self.p_tech.pk}/basculer/"
        )
        self.tech.refresh_from_db()
        self.assertFalse(self.tech.is_active)

        self.client.post(
            f"/espace-admin/comptes/{self.p_tech.pk}/basculer/"
        )
        self.tech.refresh_from_db()
        self.assertTrue(self.tech.is_active)

    def test_suppression_compte(self):
        self.client.post(
            f"/espace-admin/comptes/{self.p_tech.pk}/supprimer/"
        )
        self.assertFalse(User.objects.filter(username="tech").exists())
        self.assertFalse(
            Operateur.objects.filter(pk=self.p_tech.pk).exists()
        )

    def test_compte_admin_protege(self):
        admin_user, admin_profil = creer_operateur(
            "admin2", Operateur.Role.ADMIN
        )
        urls_post = [
            f"/espace-admin/comptes/{admin_profil.pk}/modifier/",
            f"/espace-admin/comptes/{admin_profil.pk}/supprimer/",
            f"/espace-admin/comptes/{admin_profil.pk}/basculer/",
            f"/espace-admin/comptes/{admin_profil.pk}/mot-de-passe/",
        ]
        for url in urls_post:
            self.assertEqual(
                self.client.post(url, {}).status_code,
                403,
                url,
            )
        self.assertTrue(User.objects.filter(pk=admin_user.pk).exists())


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SeuilsTests(TestCase):
    def setUp(self):
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.client.force_login(self.admin)

    def test_valeurs_par_defaut(self):
        response = self.client.get("/espace-admin/seuils/")
        self.assertEqual(response.status_code, 200)
        seuils = ConfigurationSeuils.charger()
        self.assertEqual(seuils.temperature_min, 2.0)
        self.assertEqual(seuils.temperature_max, 8.0)
        self.assertEqual(seuils.humidity_min, 0.0)
        self.assertEqual(seuils.humidity_max, 100.0)

    def test_modification_seuils(self):
        response = self.client.post(
            "/espace-admin/seuils/",
            {
                "temperature_min": "4",
                "temperature_max": "10",
                "humidity_min": "20",
                "humidity_max": "80",
            },
        )
        self.assertRedirects(response, "/espace-admin/")
        seuils = ConfigurationSeuils.charger()
        self.assertEqual(seuils.temperature_min, 4.0)
        self.assertEqual(seuils.temperature_max, 10.0)
        self.assertEqual(seuils.humidity_min, 20.0)
        self.assertEqual(seuils.humidity_max, 80.0)

    def test_seuils_invalides_refuses(self):
        for donnees in (
            {
                "temperature_min": "10",
                "temperature_max": "2",
                "humidity_min": "0",
                "humidity_max": "100",
            },
            {
                "temperature_min": "2",
                "temperature_max": "8",
                "humidity_min": "80",
                "humidity_max": "20",
            },
            {
                "temperature_min": "2",
                "temperature_max": "8",
                "humidity_min": "-1",
                "humidity_max": "100",
            },
        ):
            response = self.client.post(
                "/espace-admin/seuils/", donnees
            )
            self.assertEqual(response.status_code, 200)

    def test_seuils_reserves_a_admin(self):
        self.client.force_login(self.tech)
        self.assertEqual(
            self.client.get("/espace-admin/seuils/").status_code, 403
        )
        self.assertEqual(
            self.client.post(
                "/espace-admin/seuils/",
                {
                    "temperature_min": "0",
                    "temperature_max": "100",
                    "humidity_min": "0",
                    "humidity_max": "100",
                },
            ).status_code,
            403,
        )

    def test_detection_utilise_les_seuils_bd(self):
        seuils = ConfigurationSeuils.charger()
        seuils.temperature_min = 4
        seuils.temperature_max = 10
        seuils.humidity_min = 20
        seuils.humidity_max = 80
        seuils.save()

        client = APIClient()
        client.post(
            "/api/post",
            {"temperature": 9, "humidity": 50},
            format="json",
        )
        self.assertEqual(Incident.objects.count(), 0)

        client.post(
            "/api/post",
            {"temperature": 11, "humidity": 50},
            format="json",
        )
        incident = Incident.objects.get(en_cours=True)
        self.assertEqual(incident.temperature_min, 11)
        self.assertIsNone(incident.humidity_min)

        client.post(
            "/api/post",
            {"temperature": 5, "humidity": 15},
            format="json",
        )
        incident.refresh_from_db()
        self.assertEqual(incident.humidity_min, 15)
        self.assertTrue(incident.en_cours)

        client.post(
            "/api/post",
            {"temperature": 5, "humidity": 50},
            format="json",
        )
        incident.refresh_from_db()
        self.assertFalse(incident.en_cours)


@override_settings(
    PASSWORD_HASHERS=FAST_HASHERS,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST_USER="alertes@example.com",
    TELEGRAM_BOT_TOKEN="token-test",
    TELEGRAM_CHAT_ID="chat-test",
)
class NotificationsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.telegram_patcher = patch("telebot.TeleBot")
        self.telegram = self.telegram_patcher.start()
        self.addCleanup(self.telegram_patcher.stop)

    def envoyer(self, temperature, humidity=50, execute=True):
        with self.captureOnCommitCallbacks(execute=execute):
            return self.client.post(
                "/api/post",
                {"temperature": temperature, "humidity": humidity},
                format="json",
            )

    def test_alerte_puis_retablissement_sans_doublon(self):
        self.assertEqual(self.envoyer(9).status_code, 201)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("Température", message.subject)
        self.assertIn("9 °C", message.body)
        self.assertIn("seuil maximal dépassé (8 °C)", message.body)
        self.assertIn("Date :", message.body)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 1
        )

        # Même incident actif : aucune nouvelle notification
        self.envoyer(10)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 1
        )

        # Retour dans la plage : notification de rétablissement
        self.envoyer(6)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("Rétablissement", mail.outbox[1].subject)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 2
        )

        # Nouvelle anomalie : nouvel incident et nouvelle alerte
        self.envoyer(9)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(Incident.objects.count(), 2)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 3
        )

    def test_alerte_humidite(self):
        seuils = ConfigurationSeuils.charger()
        seuils.humidity_min = 30
        seuils.humidity_max = 70
        seuils.save()

        self.envoyer(5, humidity=20)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Humidité", mail.outbox[0].subject)
        self.assertIn("20 %", mail.outbox[0].body)
        self.assertIn("seuil minimal dépassé (30 %)", mail.outbox[0].body)

        incident = Incident.objects.get(en_cours=True)
        self.assertEqual(incident.humidity_min, 20)
        self.assertIsNone(incident.temperature_min)

    def test_aucune_notification_dans_la_plage(self):
        self.envoyer(5, humidity=50)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 0
        )

    def test_echec_email_n_empeche_pas_telegram(self):
        with patch(
            "DHT.notifications.send_mail",
            side_effect=RuntimeError("SMTP indisponible"),
        ):
            response = self.envoyer(9)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            self.telegram.return_value.send_message.call_count, 1
        )

    def test_echec_telegram_n_empeche_pas_email(self):
        self.telegram.return_value.send_message.side_effect = RuntimeError(
            "Telegram indisponible"
        )
        response = self.envoyer(9)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(mail.outbox), 1)

    def test_seuils_bd_utilises_dans_le_message(self):
        seuils = ConfigurationSeuils.charger()
        seuils.temperature_max = 10
        seuils.save()

        self.envoyer(9)
        self.assertEqual(len(mail.outbox), 0)

        self.envoyer(11)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("seuil maximal dépassé (10 °C)", mail.outbox[0].body)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SecuriteConfigurationTests(TestCase):
    def test_cookies_et_hsts_pilotes_par_env(self):
        from django.conf import settings

        self.assertTrue(hasattr(settings, "SESSION_COOKIE_SECURE"))
        self.assertTrue(hasattr(settings, "CSRF_COOKIE_SECURE"))
        self.assertTrue(hasattr(settings, "SECURE_HSTS_SECONDS"))
        self.assertTrue(hasattr(settings, "STATIC_ROOT"))
        self.assertTrue(hasattr(settings, "REST_FRAMEWORK"))


class CompteurIncidentTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def envoyer(self, temperature, humidity=50):
        return self.client.post(
            "/api/post",
            {"temperature": temperature, "humidity": humidity},
            format="json",
        )

    def test_compteur_ouvert_incremente_et_conserve(self):
        self.envoyer(5)
        self.assertEqual(Incident.objects.count(), 0)

        self.envoyer(9)
        incident = Incident.objects.get(en_cours=True)
        self.assertEqual(incident.compteur, 1)

        self.envoyer(11)
        incident.refresh_from_db()
        self.assertEqual(incident.compteur, 2)

        self.envoyer(1)
        incident.refresh_from_db()
        self.assertEqual(incident.compteur, 3)

        self.envoyer(6)
        incident.refresh_from_db()
        self.assertFalse(incident.en_cours)
        self.assertEqual(incident.compteur, 3)

        self.envoyer(7)
        self.assertEqual(Incident.objects.count(), 1)

        self.envoyer(9)
        self.assertEqual(Incident.objects.count(), 2)
        nouvel_incident = Incident.objects.filter(en_cours=True).get()
        self.assertEqual(nouvel_incident.compteur, 1)
        incident.refresh_from_db()
        self.assertEqual(incident.compteur, 3)

    def test_compteur_incremente_une_fois_par_mesure(self):
        seuils = ConfigurationSeuils.charger()
        seuils.humidity_min = 30
        seuils.humidity_max = 70
        seuils.save()

        self.envoyer(9, 20)
        incident = Incident.objects.get(en_cours=True)
        self.assertEqual(incident.compteur, 1)

        self.envoyer(9, 20)
        incident.refresh_from_db()
        self.assertEqual(incident.compteur, 2)
        self.assertEqual((incident.temperature_min, incident.temperature_max), (9, 9))
        self.assertEqual((incident.humidity_min, incident.humidity_max), (20, 20))

    def test_compteur_humidite_hors_plage(self):
        seuils = ConfigurationSeuils.charger()
        seuils.humidity_min = 30
        seuils.humidity_max = 70
        seuils.save()

        self.envoyer(5, 20)
        incident = Incident.objects.get(en_cours=True)
        self.assertEqual(incident.compteur, 1)
        self.assertEqual(incident.humidity_min, 20)
        self.assertIsNone(incident.temperature_min)

        self.envoyer(5, 80)
        incident.refresh_from_db()
        self.assertEqual(incident.compteur, 2)
        self.assertEqual((incident.humidity_min, incident.humidity_max), (20, 80))

        self.envoyer(5, 50)
        incident.refresh_from_db()
        self.assertFalse(incident.en_cours)
        self.assertEqual(incident.compteur, 2)

    def test_visibilite_operateurs_par_seuils(self):
        from .services import operateurs_visibles

        self.assertEqual(operateurs_visibles(0), [])
        self.assertEqual(operateurs_visibles(1), ["TECH"])
        self.assertEqual(operateurs_visibles(3), ["TECH"])
        self.assertEqual(operateurs_visibles(4), ["TECH", "MANAGER"])
        self.assertEqual(operateurs_visibles(6), ["TECH", "MANAGER"])
        self.assertEqual(
            operateurs_visibles(7), ["TECH", "MANAGER", "CEO"]
        )


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class ApiIncidentTests(TestCase):
    def setUp(self):
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.manager, _ = creer_operateur("manager", Operateur.Role.MANAGER)
        self.ceo, _ = creer_operateur("ceo", Operateur.Role.CEO)
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)
        self.client = APIClient()

    def creer_incident(self, compteur=1, en_cours=True):
        return Incident.objects.create(
            debut=timezone.now(),
            temperature_min=9,
            temperature_max=11,
            compteur=compteur,
            en_cours=en_cours,
            fin=None if en_cours else timezone.now(),
        )

    def test_status_refuse_anonyme(self):
        response = self.client.get("/api/incident/status")
        self.assertIn(response.status_code, (401, 403))

    def test_status_sans_incident(self):
        self.client.force_login(self.tech)
        response = self.client.get("/api/incident/status")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["en_cours"])
        self.assertEqual(data["compteur"], 0)
        self.assertIsNone(data["incident"])
        self.assertEqual(
            [op["visible"] for op in data["operateurs"]],
            [False, False, False],
        )

    def test_status_visibilite_aux_seuils(self):
        incident = self.creer_incident(compteur=0)
        self.client.force_login(self.tech)
        attendus = {
            0: (False, False, False),
            1: (True, False, False),
            3: (True, False, False),
            4: (True, True, False),
            6: (True, True, False),
            7: (True, True, True),
        }
        for compteur, valeurs in attendus.items():
            with self.subTest(compteur=compteur):
                incident.compteur = compteur
                incident.save(update_fields=["compteur"])
                response = self.client.get("/api/incident/status")
                data = response.json()
                self.assertEqual(
                    tuple(op["visible"] for op in data["operateurs"]),
                    valeurs,
                )
                self.assertEqual(data["compteur"], compteur)

    def test_status_admin_lecture_seule(self):
        incident = self.creer_incident(compteur=7)
        self.client.force_login(self.admin)
        data = self.client.get("/api/incident/status").json()
        self.assertEqual(data["role_courant"], "ADMIN")
        self.assertTrue(all(op["visible"] for op in data["operateurs"]))
        self.assertTrue(
            all(not op["editable"] for op in data["operateurs"])
        )
        self.assertEqual(data["incident"]["id"], incident.pk)

    def test_status_apres_cloture(self):
        self.creer_incident(compteur=3, en_cours=False)
        self.client.force_login(self.tech)
        data = self.client.get("/api/incident/status").json()
        self.assertFalse(data["en_cours"])
        self.assertEqual(data["compteur"], 0)
        self.assertIsNone(data["incident"])

    def test_ack_role_connecte_et_horodatage(self):
        for utilisateur, numero in (
            (self.tech, 1),
            (self.manager, 2),
            (self.ceo, 3),
        ):
            with self.subTest(role=numero):
                Incident.objects.all().delete()
                incident = self.creer_incident(compteur=7)
                self.client.force_login(utilisateur)
                response = self.client.post(
                    "/api/incident/ack",
                    {
                        "message": f"Message {numero}",
                        "op": 99,
                        "role": "ADMIN",
                    },
                    format="json",
                )
                self.assertEqual(response.status_code, 200)
                data = response.json()
                operateur = data["operateurs"][numero - 1]
                self.assertTrue(operateur["ack"])
                self.assertEqual(operateur["message"], f"Message {numero}")
                self.assertIsNotNone(operateur["saved_at"])
                self.assertFalse(operateur["editable"])
                incident.refresh_from_db()
                self.assertTrue(getattr(incident, f"ack{numero}"))
                self.assertEqual(
                    getattr(incident, f"message{numero}"),
                    f"Message {numero}",
                )
                self.assertIsNotNone(
                    getattr(incident, f"ack{numero}_le")
                )
                for autre in {1, 2, 3} - {numero}:
                    self.assertFalse(getattr(incident, f"ack{autre}"))
                    self.assertIsNone(getattr(incident, f"ack{autre}_le"))

    def test_ack_message_optionnel(self):
        incident = self.creer_incident(compteur=1)
        self.client.force_login(self.tech)
        response = self.client.post(
            "/api/incident/ack", {}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        incident.refresh_from_db()
        self.assertTrue(incident.ack1)
        self.assertEqual(incident.message1, "")
        self.assertIsNotNone(incident.ack1_le)

    def test_ack_double_refuse(self):
        incident = self.creer_incident(compteur=1)
        self.client.force_login(self.tech)
        self.assertEqual(
            self.client.post(
                "/api/incident/ack", {"message": "Premier"}, format="json"
            ).status_code,
            200,
        )
        incident.refresh_from_db()
        date_initiale = incident.ack1_le
        response = self.client.post(
            "/api/incident/ack", {"message": "Second"}, format="json"
        )
        self.assertEqual(response.status_code, 409)
        incident.refresh_from_db()
        self.assertEqual(incident.message1, "Premier")
        self.assertEqual(incident.ack1_le, date_initiale)

    def test_ack_admin_refuse(self):
        incident = self.creer_incident(compteur=1)
        self.client.force_login(self.admin)
        response = self.client.post(
            "/api/incident/ack", {"message": "Admin"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        incident.refresh_from_db()
        self.assertFalse(incident.ack1)
        self.assertFalse(incident.ack2)
        self.assertFalse(incident.ack3)

    def test_ack_anonyme_refuse(self):
        self.creer_incident(compteur=1)
        response = self.client.post(
            "/api/incident/ack", {"message": "Anonyme"}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_ack_sans_incident_retourne_404(self):
        self.client.force_login(self.tech)
        response = self.client.post(
            "/api/incident/ack", {"message": "Rien"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_ack_incident_cloture_refuse(self):
        self.creer_incident(compteur=1, en_cours=False)
        self.client.force_login(self.tech)
        response = self.client.post(
            "/api/incident/ack", {"message": "Clos"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_ack_incident_id_obsolete_refuse(self):
        incident = self.creer_incident(compteur=1)
        self.client.force_login(self.tech)
        response = self.client.post(
            "/api/incident/ack",
            {"message": "Ancien", "incident_id": incident.pk + 999},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        incident.refresh_from_db()
        self.assertFalse(incident.ack1)

    def test_ack_incident_id_invalide_refuse(self):
        self.creer_incident(compteur=1)
        self.client.force_login(self.tech)
        response = self.client.post(
            "/api/incident/ack",
            {"message": "Test", "incident_id": "abc"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_ack_get_refuse(self):
        self.client.force_login(self.tech)
        response = self.client.get("/api/incident/ack")
        self.assertEqual(response.status_code, 405)


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class ArchivesIncidentsTests(TestCase):
    def setUp(self):
        self.tech, _ = creer_operateur("tech", Operateur.Role.TECH)
        self.manager, _ = creer_operateur(
            "manager", Operateur.Role.MANAGER
        )
        self.ceo, _ = creer_operateur("ceo", Operateur.Role.CEO)
        self.admin, _ = creer_operateur("admin", Operateur.Role.ADMIN)
        debut = timezone.now() - timedelta(hours=2)
        fin = debut + timedelta(minutes=30)
        self.ferme = Incident.objects.create(
            debut=debut,
            fin=fin,
            en_cours=False,
            duree=fin - debut,
            temperature_min=1,
            temperature_max=11,
            humidity_min=35,
            humidity_max=80,
            compteur=3,
            ack1=True,
            message1="Intervention technicien",
            ack1_le=debut + timedelta(minutes=5),
            ack2=True,
            message2="Manager informé",
            ack2_le=debut + timedelta(minutes=10),
            ack3=False,
        )
        self.ouvert = Incident.objects.create(
            debut=timezone.now(),
            temperature_min=9,
            temperature_max=12,
            compteur=2,
        )

    def test_archive_refuse_anonyme(self):
        response = self.client.get("/incident/archive/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_archive_liste_uniquement_les_clotures(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/incident/archive/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context["incidents"]), [self.ferme]
        )
        self.assertContains(response, self.ferme.debut.strftime("%d/%m/%Y"))
        self.assertContains(response, "11,0 °C")
        self.assertContains(response, ">3<", html=False)
        self.assertContains(
            response,
            reverse("incident_detail", args=[self.ferme.pk]),
        )
        self.assertNotContains(
            response,
            reverse("incident_detail", args=[self.ouvert.pk]),
        )

    def test_archive_vide(self):
        Incident.objects.all().delete()
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get("/incident/archive/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Aucun incident archivé.")

    def test_detail_affiche_infos_et_commentaires(self):
        self.client.login(username="manager", password=MOT_DE_PASSE)
        url = reverse("incident_detail", args=[self.ferme.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"incident #{self.ferme.pk}")
        self.assertContains(response, "Clôturé")
        self.assertContains(response, "3 mesure(s) hors plage")
        self.assertContains(response, "Intervention technicien")
        self.assertContains(response, "Manager informé")
        self.assertContains(response, "1,0 °C")
        self.assertContains(response, "11,0 °C")
        self.assertContains(response, "35,0 %")
        self.assertContains(response, "80,0 %")
        self.assertContains(response, "Opérateur 1")
        self.assertContains(response, "Opérateur 2")
        self.assertContains(response, "Opérateur 3")

    def test_detail_incident_ouvert(self):
        self.client.login(username="ceo", password=MOT_DE_PASSE)
        response = self.client.get(
            reverse("incident_detail", args=[self.ouvert.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "En cours")
        self.assertContains(response, "Non terminée")

    def test_detail_404(self):
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.get(
            reverse("incident_detail", args=[99999])
        )
        self.assertEqual(response.status_code, 404)

    def test_archive_et_detail_accessibles_aux_quatre_roles(self):
        for username in ("tech", "manager", "ceo", "admin"):
            with self.subTest(role=username):
                self.client.login(
                    username=username, password=MOT_DE_PASSE
                )
                self.assertEqual(
                    self.client.get("/incident/archive/").status_code, 200
                )
                self.assertEqual(
                    self.client.get(
                        reverse("incident_detail", args=[self.ferme.pk])
                    ).status_code,
                    200,
                )

    def test_visibilite_ack_sur_page_incidents(self):
        self.ouvert.compteur = 3
        self.ouvert.save(update_fields=["compteur"])
        url_ack = reverse("ack", args=[self.ouvert.pk])

        self.client.login(username="manager", password=MOT_DE_PASSE)
        response = self.client.get("/incidents/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, url_ack)
        self.assertContains(
            response, "Visible à partir de 4 mesure(s) hors plage"
        )
        self.assertContains(response, reverse("incident_archive"))

        self.ouvert.compteur = 4
        self.ouvert.save(update_fields=["compteur"])
        response = self.client.get("/incidents/")
        self.assertContains(response, url_ack)

        self.client.login(username="admin", password=MOT_DE_PASSE)
        response = self.client.get("/incidents/")
        self.assertNotContains(response, url_ack)
        self.assertContains(response, "Lecture seule (ADMIN)")

        self.ferme.compteur = 8
        self.ferme.save(update_fields=["compteur"])
        self.client.login(username="ceo", password=MOT_DE_PASSE)
        response = self.client.get("/incidents/")
        self.assertNotContains(
            response, reverse("ack", args=[self.ferme.pk])
        )
        self.assertContains(response, "Incident clôturé — lecture seule")

    def test_ack_formulaire_renseigne_date(self):
        self.ouvert.compteur = 1
        self.ouvert.save(update_fields=["compteur"])
        self.client.login(username="tech", password=MOT_DE_PASSE)
        response = self.client.post(
            reverse("ack", args=[self.ouvert.pk]),
            {"message": "Vu par le technicien"},
        )
        self.assertRedirects(response, "/incidents/")
        self.ouvert.refresh_from_db()
        self.assertTrue(self.ouvert.ack1)
        self.assertEqual(self.ouvert.message1, "Vu par le technicien")
        self.assertIsNotNone(self.ouvert.ack1_le)
        self.assertIsNone(self.ouvert.ack2_le)

    def test_dashboard_affiche_panneau_incident_pour_tous_les_roles(self):
        for username, url in (
            ("tech", "/tech/"),
            ("manager", "/manager/"),
            ("ceo", "/ceo/"),
            ("admin", "/espace-admin/"),
        ):
            with self.subTest(role=username):
                self.client.login(
                    username=username, password=MOT_DE_PASSE
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="incidentLivePanel"')
                self.assertContains(
                    response, reverse("api_incident_status")
                )
                self.assertContains(response, reverse("api_incident_ack"))
                self.assertContains(response, "Compteur d'alertes")
                self.assertContains(response, reverse("incident_archive"))
