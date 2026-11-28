from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from .selectors import content_selector as content


def page_detail(request, slug: str):
    page = content.get_page(slug)
    if page is None:
        raise Http404
    return render(request, "content/page_detail.html", {"page": page})


def article_list(request):
    page_obj = Paginator(content.list_articles(), 12).get_page(request.GET.get("page"))
    return render(request, "content/article_list.html", {"page_obj": page_obj})


def article_detail(request, slug: str):
    article = content.get_article(slug)
    if article is None:
        raise Http404
    return render(
        request,
        "content/article_detail.html",
        {"article": article, "recent": content.list_recent_articles(exclude_id=article.pk)},
    )


def review_list(request):
    tag = request.GET.get("tag") or None
    page_obj = Paginator(content.list_review_cases(tag), 24).get_page(request.GET.get("page"))
    context = {"page_obj": page_obj, "tags": content.list_review_tags(), "current_tag": tag}
    template = "content/partials/review_results.html" if request.htmx else "content/review_list.html"
    return render(request, template, context)


def research_list(request):
    return render(request, "content/research_list.html", {"docs": content.list_research_docs()})


def award_list(request):
    return render(request, "content/award_list.html", {"awards": content.list_awards()})


def contact(request):
    return render(request, "content/contact.html", {"page": content.get_page("contact")})
