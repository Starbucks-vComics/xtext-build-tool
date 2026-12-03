from __future__ import annotations

from types import SimpleNamespace

from core.data.presentation.usecases import UseCasesPumlRenderer


class UseCase(SimpleNamespace):
    __hash__ = object.__hash__


def test_usecase_renderer_draws_controller_boundaries_and_includes():
    weight = UseCase(
        name="GetCapsuleWeight", description="Read capsule weight.",
        boundary="Module Controller", includes=[], refine=None,
    )
    dispense = UseCase(
        name="DispenseCapsule", description="Release one capsule.",
        boundary="Module Controller", includes=[], refine=None,
    )
    request_capsule = UseCase(
        name="RequestCapsule", description=None,
        boundary="Main Controller", includes=[weight, dispense], refine=None,
    )
    user = SimpleNamespace(name="User", acts=[request_capsule])
    model = SimpleNamespace(name="ModuleControllerUseCases", actor=[user], contains=[
        request_capsule, weight, dispense,
    ])

    diagram = UseCasesPumlRenderer().render(model, omit_refines=True)

    assert 'rectangle "Main Controller"' in diagram
    assert 'rectangle "Module Controller"' in diagram
    assert 'usecase "RequestCapsule" as uc_RequestCapsule' in diagram
    assert "uc_RequestCapsule ..> uc_GetCapsuleWeight : <<include>>" in diagram
    assert "uc_RequestCapsule ..> uc_DispenseCapsule : <<include>>" in diagram
    assert "actor_User --> uc_RequestCapsule" in diagram
