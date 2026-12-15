import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ChunkingStrategy = Literal["FIXED_SIZE", "RECURSIVE"]
EmbeddingModel = Literal["sentence-transformers/all-MiniLM-L6-v2"]


class IndexingConfigurationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: Annotated[str | None, Field(max_length=1000)] = None
    chunking_strategy: ChunkingStrategy = "FIXED_SIZE"
    chunk_size: Annotated[int, Field(gt=0, le=254)] = 200
    chunk_overlap: Annotated[int, Field(ge=0, le=253)] = 40
    embedding_model: EmbeddingModel = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimensions: Literal[384] = 384
    preprocessing_version: Literal["infera-clean-v1"] = "infera-clean-v1"
    is_default: bool = False

    @model_validator(mode="after")
    def validate_chunk_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("Chunk overlap must be smaller than chunk size")
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Name cannot be blank")
        if self.description is not None:
            self.description = self.description.strip() or None
        return self


class IndexingConfigurationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    chunking_strategy: ChunkingStrategy | None = None
    chunk_size: Annotated[int | None, Field(gt=0, le=254)] = None
    chunk_overlap: Annotated[int | None, Field(ge=0, le=253)] = None
    embedding_model: EmbeddingModel | None = None
    embedding_dimensions: Literal[384] | None = None
    preprocessing_version: Literal["infera-clean-v1"] | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        for field in (
            "name",
            "chunking_strategy",
            "chunk_size",
            "chunk_overlap",
            "embedding_model",
            "embedding_dimensions",
            "preprocessing_version",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.name is not None:
            self.name = self.name.strip()
            if not self.name:
                raise ValueError("Name cannot be blank")
        if self.description is not None:
            self.description = self.description.strip() or None
        return self


class IndexingConfigurationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None
    chunking_strategy: ChunkingStrategy
    chunk_size: int
    chunk_overlap: int
    embedding_model: str
    embedding_dimensions: int
    preprocessing_version: str
    is_default: bool
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
