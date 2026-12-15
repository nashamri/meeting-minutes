/* The program of "Meeting Minutes.app": it starts the Python of the bundle in this very process, so that macOS sees
 * the bundle (its name and its icon in the Dock) and not a "python" beside it.
 * Contents/Resources has python/ (the standalone build), raven/, site-packages/ and app/. */
#include <dlfcn.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void put(const char* name, const char* resources, const char* tail) {
	char value[PATH_MAX * 2];
	snprintf(value, sizeof(value), "%s/%s", resources, tail);
	setenv(name, value, 1);
}

int main(int argc, char** argv) {
	char path[PATH_MAX], real[PATH_MAX], resources[PATH_MAX], value[PATH_MAX * 4];
	uint32_t size = sizeof(path);
	if (_NSGetExecutablePath(path, &size) != 0 || !realpath(path, real)) {
		fprintf(stderr, "meeting-minutes: cannot find itself\n");
		return 1;
	}
	/* .../Contents/MacOS/meeting-minutes -> .../Contents/Resources */
	char* slash = strrchr(real, '/');
	if (slash) *slash = 0;
	slash = strrchr(real, '/');
	if (slash) *slash = 0;
	snprintf(resources, sizeof(resources), "%s/Resources", real);

	put("PYTHONHOME", resources, "python");
	snprintf(value, sizeof(value), "%s/raven:%s/site-packages:%s/app", resources, resources, resources);
	setenv("PYTHONPATH", value, 1);
	put("RAVEN_LIBRARY", resources, "raven/libraven.dylib");
	put("HUNSPELL_LIBRARY", resources, "app/libhunspell.dylib");
	put("RAVEN_PDFIUM", resources, "app/libpdfium.dylib");
	setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
	setenv("PYTHONUTF8", "1", 1);
	setenv("PYTHONWARNINGS", "ignore::SyntaxWarning", 1);

	snprintf(value, sizeof(value), "%s/python/lib/libpython3.12.dylib", resources);
	void* python = dlopen(value, RTLD_NOW | RTLD_GLOBAL);
	if (!python) {
		fprintf(stderr, "meeting-minutes: %s\n", dlerror());
		return 1;
	}
	int (*run)(int, char**) = (int (*)(int, char**))dlsym(python, "Py_BytesMain");
	if (!run) {
		fprintf(stderr, "meeting-minutes: Py_BytesMain not found\n");
		return 1;
	}
	/* MEETING_MINUTES_ENTRY: another script with the same Python and libraries (the smoke test of the package) */
	const char* entry = getenv("MEETING_MINUTES_ENTRY");
	char script[PATH_MAX * 2];
	snprintf(script, sizeof(script), "%s/app/main.py", resources);
	char* arguments[argc + 3];
	int count = 0;
	arguments[count++] = argv[0];
	arguments[count++] = (char*)(entry && *entry ? entry : script);
	/* macOS adds -psn_... when the app is opened from the Finder in old versions: the app takes no arguments of that kind */
	for (int i = 1; i < argc; i++) {
		if (strncmp(argv[i], "-psn_", 5) != 0) arguments[count++] = argv[i];
	}
	arguments[count] = NULL;
	return run(count, arguments);
}
