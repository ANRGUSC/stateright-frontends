PREFIX ?= /usr/local
CXXFLAGS ?= -O2 -g -Wall -Wextra -Wpedantic
.PHONY: all install clean native
all: channel
native:
	$(MAKE) -C ../c
channel: channel.cpp stateright.hpp native
	$(CXX) -std=c++17 $(CPPFLAGS) -I../c $(CXXFLAGS) $< ../c/libstateright.a $(LDFLAGS) -ljson-c -o $@
install:
	$(MAKE) -C ../c install PREFIX="$(PREFIX)" DESTDIR="$(DESTDIR)"
	install -Dm644 stateright.hpp $(DESTDIR)$(PREFIX)/include/stateright.hpp
clean:
	rm -f channel
