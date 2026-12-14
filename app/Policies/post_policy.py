class PostPolicy:
    def before(self, user, ability, *args):
        if getattr(user, "role", None) == "admin":
            return True
        return None

    def view_any(self, user): return True
    def view(self, user, post): return True
    def create(self, user): return user is not None
    def update(self, user, post): return user is not None and int(user.id) == int(post.user_id)
    def delete(self, user, post): return user is not None and int(user.id) == int(post.user_id)
