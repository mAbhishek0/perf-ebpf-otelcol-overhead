# Pinned flag set for the open-loop client. install_build.sh runs this with the
# plain compiler first and, only if that fails, with CC='gcc -std=gnu11 -fpermissive'.
CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra
olredis: olredis.c
	$(CC) $(CFLAGS) -o $@ $<
clean:
	rm -f olredis
