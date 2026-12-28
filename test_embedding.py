from app.embedding import generate_image_embedding

IMAGE_PATH = "sample.jpg"

try:
    vector = generate_image_embedding(IMAGE_PATH)

    print("Embedding generated successfully!")
    print(f"Dimensions : {len(vector)}")
    print(f"First 5 values: {vector[:5]}")

except Exception as e:
    print(f"Error: {e}")