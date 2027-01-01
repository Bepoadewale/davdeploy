"""A fake build session of a customer's deploy role, for the customer-account builders."""

from __future__ import annotations

ACCOUNT = "111122223333"
REGION = "eu-north-1"


class FakeCodeBuild:
    def __init__(self, owner: FakeBuildSession, region: str) -> None:
        self.owner, self.region = owner, region

    def batch_get_projects(self, *, names):
        present = self.region == self.owner.builder_region
        return {"projects": [{"name": name} for name in names] if present else [], "projectsNotFound": []}

    def start_build(self, **request):
        self.owner.started.append({"region": self.region, **request})
        project = request["projectName"]
        return {"build": {"id": f"{project}:1",
                          "arn": f"arn:aws:codebuild:{self.region}:{ACCOUNT}:build/{project}:1"}}

    def stop_build(self, *, id):
        self.owner.stopped.append(id)


class FakeBuildSession:
    def __init__(self, builder_region: str = REGION) -> None:
        self.builder_region = builder_region
        self.started: list[dict] = []
        self.stopped: list[str] = []

    def client(self, service: str, region_name: str):
        assert service == "codebuild"
        return FakeCodeBuild(self, region_name)
