set -e
echo "listen_addresses = '*'
authentication_timeout = 600" >> /etc/postgresql/17/main/postgresql.conf
echo "host all all all scram-sha-256" >> /etc/postgresql/17/main/pg_hba.conf
service postgresql start
su postgres -c "psql -q" <<Q
create database shop;
\c shop
create table orders (id int primary key, name text); insert into orders select g, case when g = 17 then 'יוסי' else 'a' end from generate_series(1, 20) g; analyze orders;
create role reader login password 'E2E-SECRET-COOKIE-VALUE-reader'; grant pg_read_all_data to reader;
create role writer login password 'E2E-SECRET-COOKIE-VALUE-reader'; grant select, insert on orders to writer;
create role copier login replication password 'E2E-SECRET-COOKIE-VALUE-reader';
alter role postgres password 'E2E-SECRET-COOKIE-VALUE-reader';
Q
service postgresql stop
supervisord -c /etc/supervisor/supervisord.conf
(sleep 5; curl -s http://127.0.0.1/hello) &
exec /usr/sbin/sshd -D -e
