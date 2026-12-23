import os

# Settings refuses to load without a real JWT secret; tests use a throwaway one.
os.environ.setdefault("RESEARCHSWARM_JWT_SECRET", "test-only-secret-" + "x" * 32)
