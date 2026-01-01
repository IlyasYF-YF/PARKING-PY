import cv2
import pickle
import json

width, height = 70, 30

# Charger les positions existantes
try:
    with open('CarParkPos', 'rb') as f:
        posList = pickle.load(f)
except:
    posList = []

def mouseClick(event, x, y, flags, params):
    if event == cv2.EVENT_LBUTTONDOWN:
        posList.append((x, y))

    if event == cv2.EVENT_RBUTTONDOWN:
        for i, pos in enumerate(posList):
            x1, y1 = pos
            if x1 < x < x1 + width and y1 < y < y1 + height:
                posList.pop(i)
                break

    # Sauvegarde positions
    with open('CarParkPos', 'wb') as f:
        pickle.dump(posList, f)

    # Export JSON (coordonnées seulement)
    export_positions_to_json()

def export_positions_to_json():
    parking_positions = []

    for i, (x, y) in enumerate(posList):
        parking_positions.append({
            "id": f"P{i+1}",
            "coords": {
                "x": x,
                "y": y,
                "width": width,
                "height": height
            }
        })

    with open("parking_positions.json", "w") as f:
        json.dump(parking_positions, f, indent=4)

cv2.namedWindow("image")
cv2.setMouseCallback("image", mouseClick)

while True:
    img = cv2.imread("./media/carParkImg.png")

    if img is None:
        print("Image non trouvée")
        break

    for pos in posList:
        cv2.rectangle(
            img,
            pos,
            (pos[0] + width, pos[1] + height),
            (255, 0, 255),
            2
        )

    cv2.imshow("image", img)

    if cv2.waitKey(1) == ord('q'):
        break

cv2.destroyAllWindows()
print("Positions sauvegardées + JSON généré")