"""Dust-mite-specific OpenTelemetry helpers shared across signals."""

from importlib.metadata import PackageNotFoundError, version

from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.semconv._incubating.attributes.vcs_attributes import (
    VCS_REF_HEAD_REVISION,
    VCS_REPOSITORY_URL_FULL,
)


def resolve_git_ref(package_version: str) -> str:
    """Extract the short commit hash from a `setuptools_scm`-derived version."""
    _, separator, local = package_version.partition("+g")
    return local.split(".", 1)[0] if separator else ""


def resolve_current_git_ref() -> str:
    """Return the running process's own git ref, or "" if unavailable."""
    try:
        return resolve_git_ref(version("controller"))
    except PackageNotFoundError:
        return ""


def resolve_vcs_attributes(repository: str | None, git_ref: str) -> dict[str, str]:
    """Return OpenTelemetry `vcs.*` resource attributes, or {} if unset."""
    if repository is None or repository == "" or not git_ref:
        return {}
    return {
        VCS_REPOSITORY_URL_FULL: repository,
        VCS_REF_HEAD_REVISION: git_ref,
    }


def service_resource(service_name: str, repository: str | None) -> Resource:
    """Return the resource every signal of `service_name` is exported with."""
    vcs_attributes = resolve_vcs_attributes(repository, resolve_current_git_ref())
    return Resource.create({SERVICE_NAME: service_name, **vcs_attributes})
