"""
Module 3.7: Proxy Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What types of proxy exist?
# A) Only caching proxy
# B) Virtual (lazy), Protection (access control), Caching, Logging proxies
# C) Only virtual proxy
# D) Only protection proxy

# Q2: How does Proxy differ from Decorator?
# A) They're identical
# B) Proxy controls access; Decorator adds behavior. Proxy often manages lifecycle.
# C) Decorator controls access
# D) Proxy adds behavior

# Q3: Which Python feature makes proxy implementation easy?
# A) __slots__
# B) __getattr__ for delegation
# C) yield
# D) lambda

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Virtual, Protection, Caching, and Logging are common proxy types
# Q2: B — Proxy controls access; Decorator adds behavior
# Q3: B — __getattr__ enables transparent delegation


# ============================================================================
# EXERCISE 1: Lazy Loading Image Proxy
# ============================================================================
# Task: Create a virtual proxy for Image that:
#   - Defers loading until display() is called
#   - Shows "Loading..." on first display
#   - Caches the loaded image for subsequent calls

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
import time


class Image(ABC):
    @abstractmethod
    def display(self):
        pass

    @abstractmethod
    def get_info(self):
        pass


class RealImage(Image):
    def __init__(self, filename):
        self._filename = filename
        self._load()

    def _load(self):
        print(f"[RealImage] Loading {self._filename} from disk...")
        time.sleep(0.1)
        self._data = f"pixel_data_{self._filename}"

    def display(self):
        return f"Displaying {self._filename}"

    def get_info(self):
        return f"{self._filename} ({len(self._data)} bytes)"


class LazyImageProxy(Image):
    def __init__(self, filename):
        self._filename = filename
        self._real_image = None

    def _ensure_loaded(self):
        if self._real_image is None:
            self._real_image = RealImage(self._filename)

    def display(self):
        self._ensure_loaded()
        return self._real_image.display()

    def get_info(self):
        if self._real_image:
            return self._real_image.get_info()
        return f"{self._filename} (not loaded yet)"


# ============================================================================
# EXERCISE 2: Caching Proxy for API Calls
# ============================================================================
# Task: Create a caching proxy that:
#   - Wraps an API client
#   - Caches responses by URL
#   - Returns cached results if available
#   - Has cache_clear() and cache_stats()

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class APIClient:
    def get(self, url):
        print(f"[API] Fetching {url}...")
        time.sleep(0.05)
        return {"url": url, "status": 200, "data": f"response_from_{url}"}


class CachingProxy:
    def __init__(self, client):
        self._client = client
        self._cache = {}
        self._hits = 0
        self._misses = 0

    def get(self, url):
        if url in self._cache:
            self._hits += 1
            print(f"[Cache] HIT for {url}")
            return self._cache[url]
        self._misses += 1
        print(f"[Cache] MISS for {url}")
        result = self._client.get(url)
        self._cache[url] = result
        return result

    def cache_clear(self):
        self._cache.clear()
        self._hits = 0
        self._misses = 0

    def cache_stats(self):
        total = self._hits + self._misses
        hit_rate = (self._hits / total * 100) if total > 0 else 0
        return {"hits": self._hits, "misses": self._misses, "hit_rate": f"{hit_rate:.1f}%"}


# ============================================================================
# EXERCISE 3: Protection Proxy (Access Control)
# ============================================================================
# Task: Create a protection proxy for a Document:
#   - Users have roles: "viewer", "editor", "admin"
#   - viewer can only read()
#   - editor can read() and write()
#   - admin can read(), write(), and delete()

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class Document:
    def __init__(self, name, content=""):
        self.name = name
        self.content = content

    def read(self):
        return self.content

    def write(self, content):
        self.content = content
        return f"Written to {self.name}"

    def delete(self):
        self.content = ""
        return f"Deleted {self.name}"


class DocumentProxy:
    PERMISSIONS = {
        "viewer": {"read"},
        "editor": {"read", "write"},
        "admin": {"read", "write", "delete"},
    }

    def __init__(self, document, user_role):
        self._document = document
        self._role = user_role

    def _check_permission(self, action):
        allowed = self.PERMISSIONS.get(self._role, set())
        if action not in allowed:
            raise PermissionError(f"Role '{self._role}' cannot {action}")

    def read(self):
        self._check_permission("read")
        return self._document.read()

    def write(self, content):
        self._check_permission("write")
        return self._document.write(content)

    def delete(self):
        self._check_permission("delete")
        return self._document.delete()


def _verify():
    # Exercise 1: virtual proxy defers loading until display() is called
    proxy = LazyImageProxy("x.jpg")
    assert proxy._real_image is None
    assert "not loaded" in proxy.get_info()
    assert proxy.display() == "Displaying x.jpg"
    assert proxy._real_image is not None  # now loaded and cached
    assert "bytes" in proxy.get_info()

    # Exercise 2: caching proxy serves repeats from cache, tracks hits/misses
    cp = CachingProxy(APIClient())
    for u in ["/a", "/b", "/a", "/a", "/b"]:
        cp.get(u)
    stats = cp.cache_stats()
    assert stats["hits"] == 3 and stats["misses"] == 2, stats
    # a cached URL returns the identical object the adaptee produced
    assert cp.get("/a") is cp.get("/a")
    cp.cache_clear()
    assert cp.cache_stats() == {"hits": 0, "misses": 0, "hit_rate": "0.0%"}

    # Exercise 3: protection proxy enforces role permissions
    doc = Document("d.txt", "content")
    viewer = DocumentProxy(doc, "viewer")
    assert viewer.read() == "content"
    for action in (lambda: viewer.write("x"), lambda: viewer.delete()):
        try:
            action()
            assert False, "viewer should be denied"
        except PermissionError:
            pass
    editor = DocumentProxy(doc, "editor")
    assert editor.write("new") == "Written to d.txt"
    try:
        editor.delete()
        assert False, "editor should not delete"
    except PermissionError:
        pass
    admin = DocumentProxy(doc, "admin")
    assert "Deleted" in admin.delete()


if __name__ == "__main__":
    print("=== Exercise 1: Lazy Image Proxy ===")
    images = [LazyImageProxy(f"photo_{i}.jpg") for i in range(5)]
    print(f"Created {len(images)} proxies (no loading yet)")
    for img in images:
        print(f"  Info: {img.get_info()}")

    print(f"\nDisplaying first image:")
    print(f"  {images[0].display()}")
    print(f"  Info after load: {images[0].get_info()}")

    print("\n=== Exercise 2: Caching Proxy ===")
    client = CachingProxy(APIClient())
    urls = ["/api/users", "/api/products", "/api/users", "/api/users", "/api/products"]
    for url in urls:
        client.get(url)
    print(f"\nStats: {client.cache_stats()}")

    print("\n=== Exercise 3: Protection Proxy ===")
    doc = Document("secret.txt", "Classified content")

    for role in ["viewer", "editor", "admin"]:
        proxy = DocumentProxy(doc, role)
        print(f"\n  Role: {role}")
        try:
            print(f"    Read: {proxy.read()}")
        except PermissionError as e:
            print(f"    Read: {e}")
        try:
            print(f"    Write: {proxy.write('new content')}")
        except PermissionError as e:
            print(f"    Write: {e}")
        try:
            print(f"    Delete: {proxy.delete()}")
        except PermissionError as e:
            print(f"    Delete: {e}")

    _verify()
    print("\n[OK] exercise_day_23.py verification passed")
