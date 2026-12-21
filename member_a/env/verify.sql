SELECT version() AS database_version;
SELECT current_database() AS name, pg_encoding_to_char(encoding) AS encoding, datcompatibility
FROM pg_database WHERE datname = current_database();
SELECT name,setting,unit FROM pg_settings
 WHERE name IN ('listen_addresses','port','unix_socket_directory','unix_socket_permissions',
 'password_encryption_type','standard_conforming_strings','TimeZone','max_connections',
 'max_process_memory','shared_buffers','work_mem','maintenance_work_mem') ORDER BY name;

