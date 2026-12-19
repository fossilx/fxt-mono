import os
import tempfile

# Tests never load plugins from the user's config folder.
os.environ.setdefault("FXT_JOURNAL_PLUGINS", tempfile.mkdtemp(prefix="fxt-plugins-"))
