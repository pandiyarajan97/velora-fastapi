from velora import JsonResource


class PostResource(JsonResource):
    def to_dict(self, request=None):
        return {
            "id": self.resource.id,
            "title": self.resource.title,
            "slug": self.resource.slug,
            "body": self.resource.body,
            "published": bool(self.resource.published),
            "author": self.when_loaded("author", lambda a: {"id": a.id, "name": a.name} if a else None),
            "tags": self.when_loaded("tags", lambda tags: [{"id": t.id, "name": t.name} for t in tags]),
            "created_at": self.resource.created_at.isoformat() if self.resource.created_at else None,
        }
