# VoicePresenter AI Django config package
# Prefer mysqlclient when loadable; fall back to pure-Python PyMySQL if _mysql DLL is blocked.
try:
    import MySQLdb  # noqa: F401
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()
