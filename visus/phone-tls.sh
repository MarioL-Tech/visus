# Called by the systemd oneshot with a private /run directory and persistent state.
address=${1:?missing TV IPv4 address}
dest="${STATE_DIRECTORY:?}/tls"
umask 077

if [[ -e "$dest" ]]; then
    # Never silently replace the identity already trusted by the phones.
    openssl x509 -in "$dest/server.pem" -checkend 0 -noout
    openssl verify -trusted "$dest/Visus-LAN.crt" -purpose sslserver -verify_ip "$address" "$dest/server.pem"
    exit 0
fi

work=$(mktemp -d "${RUNTIME_DIRECTORY:?}/ca.XXXXXXXX")
stage=$(mktemp -d "$STATE_DIRECTORY/.new.XXXXXXXX")
trap 'rm -rf -- "$work" "$stage"' EXIT

openssl req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -noenc -sha256 -days 370 -subj '/CN=Visus LAN local root' \
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout "$work/root.key" -out "$stage/Visus-LAN.crt"
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -noenc -subj '/CN=Visus Remote' -keyout "$stage/server.key" -out "$work/server.csr"
cat >"$work/extensions" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=IP:$address
EOF
openssl x509 -req -in "$work/server.csr" -CA "$stage/Visus-LAN.crt" \
    -CAkey "$work/root.key" -set_serial "0x$(openssl rand -hex 16)" \
    -extfile "$work/extensions" -days 365 -sha256 -out "$stage/server.pem"
openssl verify -trusted "$stage/Visus-LAN.crt" -purpose sslserver -verify_ip "$address" "$stage/server.pem"

chmod 0640 "$stage/server.key"
chmod 0644 "$stage/server.pem" "$stage/Visus-LAN.crt"
chmod 0755 "$stage"
mv -T "$stage" "$dest"
