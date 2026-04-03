from pydantic import BaseModel, ConfigDict


class Project(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    kind: str | None = None
