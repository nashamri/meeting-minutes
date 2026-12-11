/* meeting-minutes.exe: starts the Python that is in the folder beside it. */

#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show) {
	static wchar_t folder[32768], command[65536];
	STARTUPINFOW startup = { sizeof(startup) };
	PROCESS_INFORMATION process;
	wchar_t* slash;
	DWORD length = GetModuleFileNameW(NULL, folder, 32768);
	(void)instance;
	(void)previous;
	(void)show;
	if (!length || length >= 32768 || !(slash = wcsrchr(folder, L'\\'))) return 1;
	*slash = 0;
	swprintf(command, 65536, L"\"%ls\\python\\pythonw.exe\" -X utf8 -W ignore::SyntaxWarning \"%ls\\app\\start.py\" %ls", folder, folder, arguments);
	if (!CreateProcessW(NULL, command, NULL, NULL, FALSE, 0, NULL, NULL, &startup, &process)) {
		MessageBoxW(NULL, L"Cannot start. Unzip the whole folder first, then run meeting-minutes.exe.", L"meeting-minutes", MB_ICONERROR);
		return 1;
	}
	CloseHandle(process.hThread);
	CloseHandle(process.hProcess);
	return 0;
}
