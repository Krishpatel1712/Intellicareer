"""Initialize MySQL driver with pure-Python PyMySQL fallback if mysqlclient is unavailable."""

try:
    import MySQLdb  # noqa: F401
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()
