import datetime
import hashlib
import os
import tempfile
import wave
from collections import Counter

import altair as alt
import numpy as np
import pandas as pd
from io import BytesIO
from pylatex import Document, Figure, LongTable, NoEscape, Section, Subsection
from pylatex.utils import escape_latex
from zones.client import S3Client
from tqdm import tqdm
from PIL import Image
from chromadb.utils.embedding_functions import OpenCLIPEmbeddingFunction #type:ignore
import chromadb #type:ignore
import random
from config import CHROMA_PATH

client = S3Client()
s3 = client.s3

PREFIX_TEXT = "text/"
PREFIX_IMAGE = "image/"

SOURCE_BUCKET_IMAGE = "trusted-zone"
client.bucket_exists(SOURCE_BUCKET_IMAGE)

TARGET_BUCKET = "analytical-zone"
#TARGET_PREFIX = "audio/" -- for now none since we dont differentiate with anything else
client.bucket_exists(TARGET_BUCKET, True)
print("Connection to buckets achieved")

embedding_function = OpenCLIPEmbeddingFunction()
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
image_collection = chroma_client.get_collection(
    name="image_embeddings_collection",
    embedding_function=embedding_function)
text_collection = chroma_client.get_collection(
    name="text_embeddings_collection",
    embedding_function=embedding_function)

#Pick 200 random images from embeddings
random.seed(42)#Change if we want to get different images =)
all_ids = image_collection.get(include=[])["ids"]
sample_ids = random.sample(all_ids, k=min(200, len(all_ids)))
sample = image_collection.get(ids=sample_ids, include=["metadatas", "embeddings"])

#Get most similar text to all of them and put it in the other bucket paired by name
for i, (doc_id, embedding) in enumerate(zip(sample["ids"], sample["embeddings"]), start=1):
    filename = doc_id.split('/')[-1]
    source_key = f"{PREFIX_IMAGE}{filename}"
    ext = os.path.splitext(filename)[1]

    #Query most similar text
    text_query = text_collection.query(query_embeddings=[embedding],n_results=1,
                                 include=["documents", "metadatas", "distances"])
    text = text_query["documents"][0][0]

    #Move them both with same name + image or text into the analytical zone
    pair_path = f"training_pair_{i:03d}"
    s3.put_object(Bucket=TARGET_BUCKET,Key=f"{pair_path}_text.txt")
    s3.copy_object(Bucket=TARGET_BUCKET,
                     CopySource={"Bucket": SOURCE_BUCKET_IMAGE, "Key": source_key},
                     Key=f"{pair_path}_image{ext}")
    
    

