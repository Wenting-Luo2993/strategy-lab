#include <sqlite3ext.h>
SQLITE_EXTENSION_INIT1

static int require_current_file(sqlite3 *database) {
    int moved = 1;
    int result = sqlite3_file_control(database, "main", SQLITE_FCNTL_HAS_MOVED, &moved);
    return result == SQLITE_OK && moved == 0 ? SQLITE_OK : SQLITE_ERROR;
}

static void file_current(sqlite3_context *context, int argc, sqlite3_value **argv) {
    (void)argc;
    (void)argv;
    if (require_current_file(sqlite3_context_db_handle(context)) != SQLITE_OK) {
        sqlite3_result_error(context, "Adopted SQLite connection file changed or is unverifiable", -1);
        return;
    }
    sqlite3_result_int(context, 1);
}

int sqlite3_extension_init(sqlite3 *database, char **error, const sqlite3_api_routines *api) {
    SQLITE_EXTENSION_INIT2(api);
    /* The Unix VFS compares its actual open-file inode, not only the names
       and original descriptors that may have been restored before return. */
    if (require_current_file(database) != SQLITE_OK) {
        *error = sqlite3_mprintf("Adopted SQLite connection file changed or is unverifiable");
        return SQLITE_ERROR;
    }
    return sqlite3_create_function_v2(
        database, "strategy_lab_file_current", 0, SQLITE_UTF8 | SQLITE_DIRECTONLY,
        0, file_current, 0, 0, 0
    );
}
