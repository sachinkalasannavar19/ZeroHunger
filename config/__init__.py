"""
config/__init__.py
This file runs when Django loads the 'config' project package.
It tells PyMySQL to act as Django's MySQLdb driver so Django 6.0 can connect to MySQL 8.0.
"""

import pymysql

# Register PyMySQL as the MySQLdb module expected by Django's MySQL backend.
pymysql.install_as_MySQLdb()
