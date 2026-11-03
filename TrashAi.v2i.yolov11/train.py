from ultralytics import YOLO
def main():
    model = YOLO("yolo11s.pt")
    results = model.train(
        data="data.yaml",
        epochs=200,
        imgsz=704,
        batch=8,
        workers=4,
        degrees=10,
        translate=0.1,
        scale=0.3,
        fliplr=0.5,
        project="runs/waste",
        name="yolo11s_version_3_6000",
        patience=20,
        device=0,
    )
if __name__ == "__main__":
    main()
