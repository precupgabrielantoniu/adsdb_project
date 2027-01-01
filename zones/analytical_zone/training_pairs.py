import os
from tqdm import tqdm#type:ignore

from zones.client import S3Client, ChromaClient
import random
from config import SEED

client = S3Client()
s3 = client.s3

PREFIX_TEXT = "text/"
PREFIX_IMAGE = "images/"

SOURCE_BUCKET_IMAGE = "trusted-zone"
client.bucket_exists(SOURCE_BUCKET_IMAGE)

TARGET_BUCKET = "analytical-zone"
#TARGET_PREFIX = "audio/" -- for now none since we dont differentiate with anything else
client.bucket_exists(TARGET_BUCKET, True)
print("Connection to buckets achieved")

chroma_client = ChromaClient()
image_collection = chroma_client.get_collection("image_embeddings_collection")
text_collection = chroma_client.get_collection("text_embeddings_collection")

#Pick 200 random images from embeddings
print("Picking 200 random images from collection")
random.seed(SEED)#Change if we want to get different images =)
all_ids = image_collection.get(include=[])["ids"]
sample_ids = random.sample(all_ids, k=min(200, len(all_ids)))
sample = image_collection.get(ids=sample_ids, include=["metadatas", "embeddings"])

#Get most similar text to all of them and put it in the other bucket paired by name
with tqdm(total=len(sample["ids"]), desc=f"Deriving training pairs:") as progress:
    for i, (doc_id, embedding) in enumerate(zip(sample["ids"], sample["embeddings"]), start=1):
        filename = doc_id.split('/')[-1]
        source_key = f"{PREFIX_IMAGE}{filename}"

        #Query most similar text
        text_query = text_collection.query(query_embeddings=[embedding],n_results=1,
                                    include=["documents", "metadatas", "distances"])
        text = text_query["documents"][0][0]
        text_id = text_query["ids"][0][0]
        image_id = os.path.splitext(filename)[0]

        #Move them both with same name + image or text into the analytical zone
        pair_path = f"training_pair_{i:03d}"
        s3.put_object(Bucket=TARGET_BUCKET,
                        Body=text.encode("utf-8"),
                        Key=f"{PREFIX_TEXT}{pair_path}_text_{text_id}.json")
        s3.copy_object(Bucket=TARGET_BUCKET,
                        CopySource={"Bucket": SOURCE_BUCKET_IMAGE, "Key": source_key},
                        Key=f"{PREFIX_IMAGE}{pair_path}_image_{image_id}.jpg")
        progress.update(1)
        
    

