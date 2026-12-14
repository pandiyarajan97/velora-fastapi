from fastapi import Response
from velora import GateFacade as Gate, Str
from app.Http.Requests.requests import StorePostRequest, UpdatePostRequest
from app.Http.Resources.post_resource import PostResource
from app.Models.post import Post


class PostController:
    async def index(self, request):
        page = int(request.query_params.get("page", 1))
        posts = Post.with_relations("author", "tags").published().latest("id").paginate(10, page)
        return PostResource.collection(posts)

    async def store(self, request: StorePostRequest):
        data = request.validated()
        post = Post.create({
            "user_id": Auth_user_id(),
            "title": data["title"],
            "slug": f"{Str.slug(data['title'])}-{Str.random(5).lower()}",
            "body": data["body"],
            "published": data.get("published", True),
        })
        return PostResource.make(post).status(201)

    async def show(self, request, post: Post):
        post = Post.with_relations("author", "tags", "comments").where("id", post.id).first_or_fail()
        return PostResource.make(post)

    async def update(self, request: UpdatePostRequest, post: Post):
        Gate.authorize("update", post)
        post.update(request.validated())
        return PostResource.make(post)

    async def destroy(self, request, post: Post):
        Gate.authorize("delete", post)
        post.delete()
        return Response(status_code=204)


def Auth_user_id() -> int:
    from velora import Auth
    return Auth.user().id
