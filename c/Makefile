PREFIX ?= /usr/local
CFLAGS ?= -O2 -g -Wall -Wextra -Wpedantic
.PHONY: all install clean
all: libstateright.a
libstateright.a: stateright.o
	$(AR) rcs $@ $^
stateright.o: stateright.c stateright.h
	$(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) -c $< -o $@
channel: channel.c libstateright.a
	$(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) $^ $(LDFLAGS) -ljson-c -o $@
install: all
	install -Dm644 stateright.h $(DESTDIR)$(PREFIX)/include/stateright.h
	install -Dm644 libstateright.a $(DESTDIR)$(PREFIX)/lib/libstateright.a
clean:
	rm -f stateright.o libstateright.a channel
