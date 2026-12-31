import html
import json
import math
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PAGE_SIZE = 100
GITHUB_API = "https://api.github.com"
GITLAB_API = "https://gitlab.com/api/v4"


def get_json(url, headers, provider):
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(
            f"{provider} API request failed with HTTP {error.code}: {url}"
        ) from error
    except URLError as error:
        raise RuntimeError(f"{provider} API request failed: {error.reason}") from error


def add_repository_language_shares(totals, languages, provider):
    if not isinstance(languages, dict):
        raise RuntimeError(f"{provider} returned an invalid languages response")

    if any(
        not isinstance(language, str)
        or isinstance(share, bool)
        or not isinstance(share, (int, float))
        or not math.isfinite(share)
        or share < 0
        for language, share in languages.items()
    ):
        raise RuntimeError(f"{provider} returned invalid language data")

    total_share = sum(languages.values())
    if total_share <= 0:
        return

    for language, share in languages.items():
        totals[language] = totals.get(language, 0) + share / total_share


def get_github_language_shares(token):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Alejantonio-language-stats",
    }
    totals = {}
    page = 1

    while True:
        repositories = get_json(
            f"{GITHUB_API}/user/repos?affiliation=owner&visibility=all"
            f"&per_page={PAGE_SIZE}&page={page}",
            headers,
            "GitHub",
        )
        if not isinstance(repositories, list):
            raise RuntimeError("GitHub returned an invalid repository list")

        for repository in repositories:
            languages_url = repository.get("languages_url")
            if not languages_url:
                raise RuntimeError("GitHub repository is missing its languages URL")
            add_repository_language_shares(
                totals,
                get_json(languages_url, headers, "GitHub"),
                "GitHub",
            )

        if len(repositories) < PAGE_SIZE:
            return totals
        page += 1


def get_gitlab_language_shares(token):
    headers = {"PRIVATE-TOKEN": token}
    totals = {}
    page = 1

    while True:
        projects = get_json(
            f"{GITLAB_API}/projects?owned=true&per_page={PAGE_SIZE}"
            f"&page={page}&order_by=id&sort=asc",
            headers,
            "GitLab",
        )
        if not isinstance(projects, list):
            raise RuntimeError("GitLab returned an invalid project list")

        for project in projects:
            project_id = project.get("id")
            if project_id is None:
                raise RuntimeError("GitLab project is missing its ID")
            add_repository_language_shares(
                totals,
                get_json(
                    f"{GITLAB_API}/projects/{project_id}/languages",
                    headers,
                    "GitLab",
                ),
                "GitLab",
            )

        if len(projects) < PAGE_SIZE:
            return totals
        page += 1


def create_svg(language_shares):
    ranked_languages = sorted(
        (
            (language, share)
            for language, share in language_shares.items()
            if share > 0
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    if not ranked_languages:
        raise RuntimeError("No programming-language data was returned")

    colors = [
        "#bd93f9",
        "#50fa7b",
        "#8be9fd",
        "#ff79c6",
        "#ffb86c",
        "#f1fa8c",
        "#ff5555",
        "#6272a4",
    ]
    width = 560
    row_height = 25
    height = 66 + row_height * len(ranked_languages)
    total_share = sum(share for _, share in ranked_languages)
    bar_width = 300
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" rx="8" fill="#282a36" stroke="#44475a" stroke-width="1.5"/>',
        '<text x="20" y="30" fill="#f8f8f2" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="bold">Languages across GitHub + GitLab</text>',
        '<text x="20" y="49" fill="#aab0c0" font-family="Segoe UI, Arial, sans-serif" font-size="11">Average language share per owned repository</text>',
    ]

    for index, (language, share) in enumerate(ranked_languages):
        y = 72 + index * row_height
        percentage = share * 100 / total_share
        filled_width = bar_width * percentage / 100
        color = colors[index % len(colors)]
        label = html.escape(language)
        parts.extend(
            [
                f'<text x="20" y="{y}" fill="#f8f8f2" font-family="Segoe UI, Arial, sans-serif" font-size="12">{label}</text>',
                f'<rect x="160" y="{y - 11}" width="{bar_width}" height="12" rx="6" fill="#44475a"/>',
                f'<rect x="160" y="{y - 11}" width="{filled_width:.2f}" height="12" rx="6" fill="{color}"/>',
                f'<text x="475" y="{y}" fill="#f8f8f2" font-family="Segoe UI, Arial, sans-serif" font-size="12">{percentage:.1f}%</text>',
            ]
        )

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    github_token = os.environ.get("GH_STATS_TOKEN")
    gitlab_token = os.environ.get("GITLAB_TOKEN")
    missing_tokens = [
        name
        for name, token in (
            ("GH_STATS_TOKEN", github_token),
            ("GITLAB_TOKEN", gitlab_token),
        )
        if not token
    ]
    if missing_tokens:
        raise RuntimeError(
            "Configure these repository Actions secrets before running this "
            f"workflow: {', '.join(missing_tokens)}"
        )

    language_shares = get_github_language_shares(github_token)
    gitlab_shares = get_gitlab_language_shares(gitlab_token)
    for language, share in gitlab_shares.items():
        language_shares[language] = language_shares.get(language, 0) + share

    output_path = Path("dist/languages.svg")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(create_svg(language_shares), encoding="utf-8")
    print(f"Generated {output_path} with {len(language_shares)} languages.")


if __name__ == "__main__":
    main()
