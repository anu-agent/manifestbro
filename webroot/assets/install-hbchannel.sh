#!/bin/sh
{
  date
  id
  /bin/sh /media/internal/downloads/autoroot.sh --curl-insecure --leave-script
  rc=$?
  echo "autoroot rc=$rc"
} > /tmp/manifestbro-install.log 2>&1
chmod 666 /tmp/manifestbro-install.log
