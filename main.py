import os
import django
import time
import cv2
import pickle
import cvzone
import numpy as np
import random
from datetime import timedelta

etat_places_precedent = {}
# Nouveau dictionnaire pour mémoriser le début d'une perturbation
timer_perturbation = {}
# Seuil : La voiture doit être absente au moins 5 secondes pour valider la sortie
SEUIL_STABILITE = 5

# --- 1. CONFIGURATION DU PONT DJANGO ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gestionParking.settings')
django.setup()

from django.utils import timezone
from parking.models import Slot, Ticket

# ---------------------------------------

# --- 2. CHEMINS DES FICHIERS ---
chemin_video = os.path.join(BASE_DIR, 'media', 'carPark.mp4')
chemin_positions = os.path.join(BASE_DIR, 'CarParkPos')

if not os.path.exists(chemin_positions):
    print("ERREUR : Le fichier CarParkPos est introuvable !")
    exit()

cap = cv2.VideoCapture(chemin_video)

with open(chemin_positions, 'rb') as f:
    posList = pickle.load(f)

width, height = 85, 48

# --- 3. MÉMOIRE DES PLACES (Pour suivre les changements d'état) ---
etat_places_precedent = {}


def gestion_tickets(nom_place, est_occupe):
    global etat_places_precedent
    try:
        # --- INITIALISATION ---
        if nom_place not in etat_places_precedent:
            etat_places_precedent[nom_place] = est_occupe
            if est_occupe:
                ticket_actif = Ticket.objects.filter(id_ticket__startswith=f"T-{nom_place}",
                                                     date_sortie__isnull=True).exists()
                if not ticket_actif:
                    unique_id = f"T-{nom_place}-{random.randint(1000, 9999)}"

                    # --- GÉNÉRATION ALÉATOIRE ---
                    # On choisit un nombre d'heures au hasard entre 1 et 5
                    heures_aleatoires = random.randint(1, 5)
                    # On choisit aussi des minutes au hasard pour plus de réalisme
                    minutes_aleatoires = random.randint(0, 59)

                    date_fictive = timezone.now() - timedelta(hours=heures_aleatoires, minutes=minutes_aleatoires)

                    Ticket.objects.create(
                        id_ticket=unique_id,
                        date_entree=date_fictive,
                        est_paye=False
                    )
                    print(f"🎫 TICKET INIT : {unique_id} (Entrée il y a {heures_aleatoires}h {minutes_aleatoires}min)")
            return
        # --- BOUCLE NORMALE ---
        etait_occupe = etat_places_precedent[nom_place]
        # 2. CAS A : UNE VOITURE SORT
        if est_occupe != etait_occupe:
            maintenant = time.time()

            # Si c'est le premier cycle où l'état change
            if nom_place not in timer_perturbation:
                timer_perturbation[nom_place] = maintenant
                return  # ON NE FAIT RIEN, on attend le prochain passage

            # On calcule depuis combien de temps l'état a changé
            duree_changement = maintenant - timer_perturbation[nom_place]

            if duree_changement < SEUIL_STABILITE:
                return  # C'est encore considéré comme une perturbation, ON NE FAIT RIEN
        else:
            # L'état est stable ou est revenu à l'original, on efface le timer
            if nom_place in timer_perturbation:
                del timer_perturbation[nom_place]
            return

        # --- SI ON ARRIVE ICI, LE CHANGEMENT EST VALIDÉ ---
        # On peut supprimer le timer et mettre à jour l'état officiel
        del timer_perturbation[nom_place]
        etat_places_precedent[nom_place] = est_occupe

        # CAS A : UNE VOITURE SORT (Validé après 5s de stabilité)
        if etait_occupe and not est_occupe:
            ticket = Ticket.objects.filter(id_ticket__startswith=f"T-{nom_place}", date_sortie__isnull=True).last()
            if ticket:
                prix = ticket.calculer_prix()
                if prix is not None:
                    ticket.est_paye = True
                    ticket.save()
                    if prix > 0:
                        print(f"💰 PAIEMENT : {ticket.id_ticket} -> {prix} DH")
                    print(f" Sortie sur {nom_place} avec ticket actif.")

        # CAS B : UNE VOITURE ENTRE
        elif not etait_occupe and est_occupe:
            unique_id = f"T-{nom_place}-{random.randint(1000, 9999)}"
            Ticket.objects.create(id_ticket=unique_id, date_entree=timezone.now(), est_paye=False)
            print(f"🚗 ENTRÉE : Ticket créé {unique_id}")

    except Exception as e:
        return


def checkParkingSpace(imgPro):
    for i, pos in enumerate(posList):
        x, y = pos
        imgCrop = imgPro[y:y + height, x:x + width]
        count = cv2.countNonZero(imgCrop)

        # Seuil de détection
        if count < 750:
            est_occupe = False
            color = (0, 255, 0)
            thickness = 5
        else:
            est_occupe = True
            color = (0, 0, 255)
            thickness = 2

        nom_place = f"Slot {i + 1}"

        # --- MISE A JOUR DJANGO ---
        # On utilise update_or_create pour être plus efficace
        Slot.objects.update_or_create(
            nom=nom_place,
            defaults={
                'est_occupe': est_occupe,
                'x': x,
                'y': y
            }
        )

        # --- GESTION DES TICKETS ---
        gestion_tickets(nom_place, est_occupe)

        # --- DESSIN ---
        cv2.rectangle(img, (x, y), (x + width, y + height), color, thickness)
        cvzone.putTextRect(img, f"P{i + 1}", (x, y - 5), scale=0.8, thickness=1, offset=0)


# --- BOUCLE PRINCIPALE ---
while True:
    # Boucle vidéo
    if cap.get(cv2.CAP_PROP_POS_FRAMES) == cap.get(cv2.CAP_PROP_FRAME_COUNT):
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        # On vide la mémoire pour que les voitures du début soient "ré-initialisées" à -2h
        etat_places_precedent.clear()

    success, img = cap.read()
    if not success:
        break

    # Traitement d'image
    imgGray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
    imgThreshold = cv2.adaptiveThreshold(
        imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, 25, 16
    )
    imgMedian = cv2.medianBlur(imgThreshold, 5)
    kernel = np.ones((3, 3), np.uint8)
    imgDilate = cv2.dilate(imgMedian, kernel, iterations=1)

    # Analyse
    checkParkingSpace(imgDilate)

    # Affichage
    cv2.imshow("Parking", img)

    if cv2.waitKey(10) == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()