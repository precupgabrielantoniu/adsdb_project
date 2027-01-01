import io
import os
from PIL import Image, ImageEnhance
from tqdm import tqdm#type:ignore

from zones.client import S3Client, ChromaClient
import random
from config import SEED
import numpy as np

client = S3Client()
s3 = client.s3

PREFIX_TEXT = "text/"
PREFIX_IMAGE = "images/"

SOURCE_BUCKET = "analytical-zone"
client.bucket_exists(SOURCE_BUCKET)

TARGET_BUCKET = "feature-engineering-zone"#Change name if you want idk how to name it this is how it is in the diapos
#TARGET_PREFIX = "audio/" -- for now none since we dont differentiate with anything else
client.bucket_exists(TARGET_BUCKET, True)
print("Connection to buckets achieved")

#Set numpy random key
rng = np.random.default_rng(SEED)

#region Helper functions
def apply_as1_augmentations(image_bytes):
    """Applies random brightness, contrast and gaussian noise. Returns jpg bytes."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    
    #Brightness random change
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.7, 1.3))#TODO Set a not too far range so the contents are not erased but can be changed

    #Contrast random change
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.7, 1.3))

    #noise random change 
    pixels = np.asarray(img, dtype=np.float32)
    noise = rng.normal(0, rng.uniform(5, 20), pixels.shape)
    img = Image.fromarray(np.clip(pixels + noise, 0, 255).astype(np.uint8))

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()

def apply_as2_augmentations(image_bytes):
    """Applies a random flip, translation (50% chance) and 0-2 cutouts. Returns jpg bytes."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = img.size

    #Randomly flip horizontaly, verticaly or both
    flip = rng.choice(["none","horizontal", "vertical", "both"])
    if flip in ("horizontal", "both"): img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if flip in ("vertical", "both"): img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    #Randomly shift up to 15% in each direction, the empty border is black
    if rng.random() < 0.5:
        dx = int(rng.uniform(-0.15, 0.15) * w)
        dy = int(rng.uniform(-0.15, 0.15) * h)
        img = img.transform((w, h), Image.Transform.AFFINE, (1, 0, -dx, 0, 1, -dy))

    #Randomly apply a cutout 0 to 2 black rectangles, each side 5-25% of the image
    for _ in range(rng.integers(0, 3)):
        cut_w = int(rng.uniform(0.05, 0.25) * w)
        cut_h = int(rng.uniform(0.05, 0.25) * h)
        x = int(rng.integers(0, w - cut_w + 1))
        y = int(rng.integers(0, h - cut_h + 1))
        img.paste((0, 0, 0), (x, y, x + cut_w, y + cut_h))

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()
#endregion

#region Splitting
#List all keys for train/test split
paginator = s3.get_paginator("list_objects_v2")
keys = [obj["Key"] for page in paginator.paginate(Bucket=SOURCE_BUCKET, Prefix=PREFIX_IMAGE)
        for obj in page.get("Contents", [])]
#Split into train and test sets
random.Random(SEED).shuffle(keys)
cut = int(len(keys) * 0.8)
splits = {"train": keys[:cut], "test": keys[cut:]}

#Find corresponding text keys to images 
text_keys = {os.path.basename(obj["Key"]).split("_text_")[0]: obj["Key"] 
             for page in paginator.paginate(Bucket=SOURCE_BUCKET, Prefix=PREFIX_TEXT)
             for obj in page.get("Contents", [])}

#endregion

#region Data augmentation
#TODO We are working under the assumption that the text does not need changing since it is text about the general animal (debatable for color)
with tqdm(total=len(keys), desc="Augmenting the images") as progress:
    for split, split_keys in splits.items():
        for key in split_keys:
            filename = key.split("/")[-1]
            image_bytes = s3.get_object(Bucket=SOURCE_BUCKET, Key=key)["Body"].read()

            #Save original image to corresponding split
            s3.put_object(Bucket=TARGET_BUCKET,
                          Key=f"{split}/original/{PREFIX_IMAGE}{filename}",
                          Body=image_bytes)

            #Find corresponding text and save it to the split 
            #TODO (since no augmentations applied to text then only one copy??? Should ask him about this)
            pair_id = os.path.basename(key).split("_image_")[0]
            text_key = text_keys[pair_id]

            s3.copy_object(Bucket=TARGET_BUCKET,
                           CopySource={"Bucket": SOURCE_BUCKET, "Key": text_key},
                           Key=f"{split}/text/{os.path.basename(text_key)}")

            if split == "train":
                file_stem = os.path.splitext(os.path.basename(key))[0]
                #Augmented set 1 (brightness, contrast, noise)
                image_e1 = apply_as1_augmentations(image_bytes)
                #Save image
                target_key = f"enhanced1/{file_stem}.jpg"
                s3.put_object(Bucket=TARGET_BUCKET,
                            Body=image_e1,
                            Key=target_key)

                #Augmented set 2 (geometric and erasing/cutout)
                image_e2 = apply_as2_augmentations(image_bytes)
                #Save image
                target_key = f"enhanced2/{file_stem}.jpg"
                s3.put_object(Bucket=TARGET_BUCKET,
                                Body=image_e2,
                                Key=target_key)

                #Agumented set 3 (combination of all the previous ones)
                image_e3 = apply_as1_augmentations(image_bytes)
                image_e3 = apply_as2_augmentations(image_e3)
                #Save image
                target_key = f"enhanced3/{file_stem}.jpg"
                s3.put_object(Bucket=TARGET_BUCKET,
                                Body=image_e3,
                                Key=target_key)
#endregion
        
    

