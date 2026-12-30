from functools import cached_property

import boto3#type:ignore
import chromadb#type:ignore
from botocore.exceptions import ClientError#type:ignore
from chromadb.errors import NotFoundError#type:ignore
from chromadb.utils.embedding_functions import OpenCLIPEmbeddingFunction#type:ignore

from config import (MINIO_ROOT_PASSWORD, MINIO_ROOT_USER, MINIO_ENDPOINT_URL,
                    CHROMA_PATH, MODEL_NAME, CHECKPOINT)

class S3Client:
    def __init__(self):
        # set up the connection with minio
        self.s3 = boto3.client('s3',
                          endpoint_url=MINIO_ENDPOINT_URL,
                          aws_access_key_id=MINIO_ROOT_USER,
                          aws_secret_access_key=MINIO_ROOT_PASSWORD)


    def bucket_exists(self, bucket_name, create = False):
        try:
            self.s3.head_bucket(Bucket=bucket_name)
        except ClientError:
            if create:
                self.s3.create_bucket(Bucket=bucket_name)
                print("Created bucket for " + bucket_name)
            else:
                raise Exception(bucket_name + " bucket does not exist")


class ChromaClient:
    # saved in the metadata of each CLIP collection to know which model created it
    CLIP_INFO = {"embedding_model": MODEL_NAME, "embedding_checkpoint": CHECKPOINT}

    def __init__(self):
        self.client = chromadb.PersistentClient(path=CHROMA_PATH)

    @cached_property
    def clip(self):
        return OpenCLIPEmbeddingFunction(
            model_name=MODEL_NAME, 
            checkpoint=CHECKPOINT, 
            device="cpu")

    def get_collection(self, name):
        """For reading --> fails if collection was created with a differnt method"""
        collection = self.client.get_collection(name=name)
        if not self.CLIP_INFO.items() <= (collection.metadata or {}).items():
            raise ValueError(f"{name} was created with a different model, re-run the exploitation zone")
        return self.client.get_collection(name=name, embedding_function=self.clip)

    def get_or_create_collection(self, name):
        """For writing --> will erase the collection and start from scratch if it was made with a different model"""
        try:
            current = self.client.get_collection(name=name).metadata or {}
            if self.CLIP_INFO.items() <= current.items():
                return self.client.get_collection(name=name, embedding_function=self.clip)
            print(f"{name} was created with a different model, erasing it")
            self.client.delete_collection(name=name)
        except NotFoundError: pass
        return self.client.create_collection(
            name=name, 
            embedding_function=self.clip, 
            metadata=self.CLIP_INFO)

    def get_audio_collection(self):
        return self.client.get_or_create_collection(
            name="audio_embeddings_collection", metadata={"hnsw:space": "cosine"})
