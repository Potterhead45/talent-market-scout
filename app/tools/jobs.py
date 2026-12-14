from langchain_core.tools import BaseTool, tool

from app.providers.base import JobSearchRequest, JobsProvider, ProviderError


def build_job_search_tool(provider: JobsProvider | None = None) -> BaseTool:
    @tool(args_schema=JobSearchRequest)
    def search_jobs(keywords: str, location: str, country: str, page: int = 1, page_size: int = 20) -> dict:
        """Search one page of public job listings for a title and location in a specified country."""
        request = JobSearchRequest(
            keywords=keywords, location=location, country=country, page=page, page_size=page_size
        )
        if provider is None:
            raise RuntimeError("Bind-only jobs tool has no execution provider.")
        try:
            return provider.search(request).model_dump(mode="json")
        except ProviderError as error:
            return {"error": {"code": error.code, "message": str(error)}}

    return search_jobs
