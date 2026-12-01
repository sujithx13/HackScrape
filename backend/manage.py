"""Run: .venv/bin/python -m backend.manage bootstrap|scrape|create-admin"""
import argparse
import asyncio
import getpass
import os
import secrets
from .db import ROOT,db,init_db,now
from .auth import hash_password
from .jobs import run_pipeline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command',choices=['bootstrap','scrape','create-admin'])
    args = parser.parse_args()
    init_db()
    if args.command=='scrape':
        asyncio.run(run_pipeline('initial'))
        with db() as con:
            run = con.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 1').fetchone()
            print(f"Sync {run['status']}: {run['found']} events, {run['pages']} pages, {run['classified']} AI decisions.")
            if run['errors']!='[]': print(run['errors'])
        return
    if args.command=='bootstrap':
        with db() as con:
            if con.execute('SELECT COUNT(*) FROM admins').fetchone()[0]:
                print('An admin already exists. Bootstrap made no changes.'); return
            password = secrets.token_urlsafe(18)
            email = 'admin@hackscrape.local'
            con.execute('INSERT INTO admins (email,name,password_hash,created_at) VALUES (?,?,?,?)',
                        (email,'Admin',hash_password(password),now()))
            credentials = ROOT/'.local-admin'
            fd = os.open(credentials,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f:
                f.write(f'Admin ID: {email}\nPassword: {password}\n')
        print('Initial admin created. Credentials are in .local-admin (owner read/write only).')
    else:
        email = input('Admin email / ID: ').strip().lower()
        name = input('Display name: ').strip()
        password = getpass.getpass('Password (12+ characters): ')
        if '@' not in email or not name or len(password)<12: raise SystemExit('Invalid name, email or password.')
        with db() as con:
            con.execute('INSERT INTO admins (email,name,password_hash,created_at) VALUES (?,?,?,?)',
                        (email,name,hash_password(password),now()))
        print('Admin created.')


if __name__=='__main__': main()
