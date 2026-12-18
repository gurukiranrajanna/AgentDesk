"""AD-69: saving twice creates two versions and the first is still readable."""
import pytest
from sqlalchemy.exc import IntegrityError

from app.artifacts import save_version
from app.models import Artifact, ArtifactVersion, Project
from tests.workspace_helpers import workspace_id


def artifact(session):
    p = Project(workspace_id=workspace_id(session), name="P")
    session.add(p)
    session.flush()
    a = Artifact(project_id=p.id, title="Spec")
    session.add(a)
    session.flush()
    return a


def test_two_saves_make_two_versions_and_keep_the_first(session):
    a = artifact(session)
    v1 = save_version(session, a, "first draft")
    session.commit()
    v2 = save_version(session, a, "second draft")
    session.commit()
    assert (v1.version_number, v2.version_number) == (1, 2)
    assert session.get(ArtifactVersion, v1.id).content == "first draft"
    assert session.get(Artifact, a.id).current_version_id == v2.id


def test_version_number_is_unique_per_artifact(session):
    a = artifact(session)
    session.add_all([ArtifactVersion(artifact_id=a.id, version_number=1, content="x"),
                     ArtifactVersion(artifact_id=a.id, version_number=1, content="y")])
    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_an_artifact_removes_its_versions(session):
    a = artifact(session)
    save_version(session, a, "x")
    session.commit()
    session.delete(a)
    session.commit()
    assert session.query(ArtifactVersion).count() == 0
