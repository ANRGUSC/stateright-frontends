#define _GNU_SOURCE
#include "stateright.h"
#include <errno.h>
#include <json-c/json.h>
#include <limits.h>
#include <signal.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <windows.h>
typedef HANDLE Channel;
#else
#include <fcntl.h>
#include <spawn.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
typedef int Channel;
#endif

typedef struct json_object J;
#define put json_object_object_add
#define append json_object_array_add
#define at json_object_array_get_idx
#define len json_object_array_length
#define obj json_object_new_object
#define array json_object_new_array
#define str json_object_new_string
#define num json_object_new_int
#define drop json_object_put
#define VERSION "stateright/1"
static J *field(J *j, const char *k) { return json_object_object_get(j, k); }
static const char *text(J *j) {
  return json_object_is_type(j, json_type_string) ? json_object_get_string(j)
                                                  : NULL;
}
static int integer(J *j, int *v) {
  if (!json_object_is_type(j, json_type_int))
    return -1;
  int64_t n = json_object_get_int64(j);
  if (n < INT_MIN || n > INT_MAX)
    return -1;
  *v = (int)n;
  return 0;
}
static int eq(const char *a, const char *b) { return a && b && !strcmp(a, b); }
enum { HAS_STEP = 1, HAS_QUANTIFIER = 2, NEEDS_PATH = 4 };
struct predicate {
  sr_pred state;
  sr_transition step;
  void *ctx;
  unsigned flags;
};
struct sr_model {
  sr_next next;
  void *ctx;
  J *initial, *nodes, *queries, *names;
  struct predicate *preds;
  J *keys, *states, *response;
  sr_result *results;
  sr_report report;
  char error[256];
  int invalid;
};
struct sr_row {
  sr_model *m;
  const char *source;
  J *actions;
  const sr_hop *expected;
  size_t count;
  int matched, failed;
};
static int fail(sr_model *m, const char *s) {
  snprintf(m->error, sizeof m->error, "%s", s);
  return -1;
}
static int invalid(sr_model *m, const char *s) {
  m->invalid = 1;
  return fail(m, s);
}
const char *sr_error(const sr_model *m) {
  return m ? m->error : "invalid model or allocation failed";
}
sr_model *sr_new(sr_next next, void *ctx) {
  if (!next)
    return NULL;
  sr_model *m = calloc(1, sizeof *m);
  if (!m)
    return NULL;
  m->next = next;
  m->ctx = ctx;
  m->initial = array();
  m->nodes = array();
  m->queries = array();
  m->names = array();
  return m;
}
static void reset(sr_model *m) {
  for (size_t i = 0; i < m->report.count; i++) {
    const sr_trace *t = m->results[i].trace;
    if (t) {
      free((void *)t->prefix);
      free((void *)t->cycle);
      free((void *)t);
    }
  }
  free(m->results);
  m->results = NULL;
  m->report = (sr_report){0};
  drop(m->keys);
  drop(m->states);
  drop(m->response);
  m->keys = m->states = m->response = NULL;
}
void sr_free(sr_model *m) {
  if (!m)
    return;
  reset(m);
  drop(m->initial);
  drop(m->nodes);
  drop(m->queries);
  drop(m->names);
  free(m->preds);
  free(m);
}
int sr_initial(sr_model *m, const char *s) {
  if (!m)
    return -1;
  if (!s)
    return invalid(m, "null initial state");
  append(m->initial, str(s));
  return 0;
}
static int node(sr_model *m, const char *op, const char *name, int l, int r,
                struct predicate p) {
  if (!m)
    return -1;
  if (!name || (!*name && (p.state || p.step)))
    return invalid(m, "invalid atom name");
  size_t i = len(m->nodes);
  if (i >= INT_MAX)
    return invalid(m, "too many nodes");
  void *v = realloc(m->preds, (i + 1) * sizeof *m->preds);
  if (!v)
    return invalid(m, "out of memory");
  m->preds = v;
  m->preds[i] = p;
  J *j = obj();
  put(j, "op", str(op));
  put(j, "name", str(name));
  put(j, "left", num(l));
  put(j, "right", num(r));
  append(m->nodes, j);
  return (int)i;
}
sr_formula sr_atom(sr_model *m, const char *name, sr_pred f, void *ctx) {
  if (m && !f)
    return invalid(m, "missing predicate");
  return node(m, "state", name, 0, 0, (struct predicate){f, NULL, ctx, 0});
}
sr_formula sr_step(sr_model *m, const char *name, sr_transition f, void *ctx) {
  if (m && !f)
    return invalid(m, "missing step predicate");
  return node(m, "step", name, 0, 0, (struct predicate){NULL, f, ctx, HAS_STEP});
}
static int valid(sr_model *m, int i) {
  return i >= 0 && (size_t)i < len(m->nodes);
}
sr_formula sr_apply(sr_model *m, sr_op op, int l, int r) {
  static const char *const ops[] = {
      "not",     "next",  "always",     "eventually", "and",     "or",
      "implies", "until", "weak_until", "release",    "leads_to",
      "exists",  "forall"};
  if (!m)
    return -1;
  int binary = op >= SR_AND && op <= SR_LEADS_TO;
  if ((unsigned)op > SR_FORALL || !valid(m, l) || (binary && !valid(m, r)))
    return invalid(m, "invalid formula");
  unsigned flags = m->preds[l].flags;
  if (binary)
    flags |= m->preds[r].flags;
  if (op == SR_EXISTS || op == SR_FORALL)
    flags = (flags & ~NEEDS_PATH) | HAS_QUANTIFIER;
  else if (op != SR_NOT && op != SR_AND && op != SR_OR && op != SR_IMPLIES)
    flags |= NEEDS_PATH;
  return node(m, ops[op], "", l, binary ? r : 0,
              (struct predicate){.flags = flags});
}
int sr_query(sr_model *m, const char *name, sr_kind k, int root,
             const sr_fair *fs, size_t n) {
  static const char *const kinds[] = {"invariant", "reach", "recover", "ltl",
                                      "ctlstar"};
  if (!m)
    return -1;
  if (!name || !*name || (unsigned)k > SR_CTLSTAR || !valid(m, root) ||
      (k < SR_LTL && !m->preds[root].state) || (n && (!fs || k < SR_LTL)) ||
      (k == SR_LTL && (m->preds[root].flags & HAS_QUANTIFIER)) ||
      (k == SR_CTLSTAR && (m->preds[root].flags & (HAS_STEP | NEEDS_PATH))))
    return invalid(m, "invalid query");
  for (size_t i = 0; i < len(m->names); i++)
    if (eq(text(at(m->names, i)), name))
      return invalid(m, "duplicate query");
  J *fair = array();
  for (size_t i = 0; i < n; i++) {
    if (!valid(m, fs[i].step) || !m->preds[fs[i].step].step) {
      drop(fair);
      return invalid(m, "invalid fairness class");
    }
    J *a = obj();
    put(a, "id", num(fs[i].step));
    put(a, "strong", json_object_new_boolean(fs[i].strong));
    append(fair, a);
  }
  J *q = obj();
  put(q, "kind", str(kinds[k]));
  put(q, "root", num(root));
  put(q, "fair", fair);
  append(m->queries, q);
  append(m->names, str(name));
  return 0;
}
static int intern(sr_model *m, const char *s) {
  J *id = field(m->keys, s);
  if (id)
    return json_object_get_int(id);
  if (len(m->states) >= INT_MAX)
    return -1;
  int i = (int)len(m->states);
  put(m->keys, s, num(i));
  append(m->states, str(s));
  return i;
}
static const char *state(sr_model *m, J *id) {
  int i;
  if (integer(id, &i) || i < 0 || (size_t)i >= len(m->states))
    return NULL;
  return text(at(m->states, (size_t)i));
}
static int truth(sr_model *m, J *dest, const char *s, const char *a,
                 const char *t) {
  J *values = array();
  put(dest, "truth", values);
  for (size_t i = 0; i < len(m->nodes); i++) {
    struct predicate p = m->preds[i];
    int b = 0;
    if (a && p.step)
      b = p.step(p.ctx, s, a, t);
    if (!a && p.state)
      b = p.state(p.ctx, s);
    if (b != 0 && b != 1)
      return -1;
    if (b)
      append(values, num((int)i));
  }
  return 0;
}
int sr_emit(sr_row *r, const char *action, const char *to) {
  if (!r)
    return -1;
  if (r->failed || !action || !*action || !to)
    return r->failed = -1;
  if (r->expected) {
    const sr_hop *h = r->expected;
    if (h->slot >= 0 && (size_t)h->slot == r->count)
      r->matched = eq(h->action, action) && eq(h->to, to);
  } else {
    int id = intern(r->m, to);
    if (id < 0)
      return r->failed = -1;
    J *a = obj();
    append(r->actions, a);
    put(a, "name", str(action));
    put(a, "to", num(id));
    if (truth(r->m, a, r->source, action, to))
      return r->failed = -1;
  }
  r->count++;
  return 0;
}
int sr_replay(sr_model *m, sr_mode mode, const sr_trace *t) {
  if (!m)
    return -1;
  if (!t || !t->start || (unsigned)mode > SR_TLC ||
      (t->prefix_len && !t->prefix) || (t->cycle_len && !t->cycle))
    return fail(m, "invalid trace");
  const char *s = NULL;
  for (size_t i = 0; i < len(m->initial); i++)
    if (eq(t->start, text(at(m->initial, i))))
      s = t->start;
  if (!s)
    return fail(m, "invalid initial state");
  for (int part = 0; part < 2; part++) {
    const char *entry = s;
    size_t n = part ? t->cycle_len : t->prefix_len;
    for (size_t i = 0; i < n; i++) {
      const sr_hop *h = (part ? t->cycle : t->prefix) + i;
      sr_row row = {.m = m, .source = s, .expected = h};
      if (m->next(m->ctx, s, &row) || row.failed)
        return fail(m, "replay callback failed");
      if (h->slot == -1)
        row.matched =
            (mode == SR_TLC || !row.count) && eq(h->action, "") && eq(h->to, s);
      if (!row.matched)
        return fail(m, "invalid slot, action or target");
      s = h->to;
    }
    if (part && !eq(entry, s))
      return fail(m, "open cycle");
  }
  return 0;
}
static int decode_hops(sr_model *m, J *a, const sr_hop **out, size_t *n) {
  if (!json_object_is_type(a, json_type_array))
    return -1;
  *n = len(a);
  sr_hop *h = calloc(*n, sizeof *h);
  *out = h;
  if (*n && !h)
    return -1;
  for (size_t i = 0; i < *n; i++) {
    J *j = at(a, i);
    h[i].action = text(field(j, "action"));
    h[i].to = state(m, field(j, "to"));
    if (integer(field(j, "slot"), &h[i].slot) || !h[i].action || !h[i].to)
      return -1;
  }
  return 0;
}
static int decode(sr_model *m, sr_options o) {
  J *msg = m->response, *results = field(msg, "results"),
    *g = field(msg, "complete");
  const char *backend = text(field(msg, "backend"));
  if (!eq(backend, o.backend == SR_BOTH ? "both"
                   : o.backend == SR_TL ? "stateright-tl"
                                        : "stateright") ||
      !json_object_is_type(results, json_type_array) ||
      len(results) != len(m->queries))
    return fail(m, "wrong backend or result count");
  sr_report *r = &m->report;
  r->backend = backend;
  r->mode = o.mode;
  if (g) {
    int s, e, d;
    if (integer(field(g, "states"), &s) || integer(field(g, "edges"), &e) ||
        integer(field(g, "depth"), &d) || s <= 0 ||
        (size_t)s != len(m->states) || e < s || d < 0 || d >= s)
      return fail(m, "invalid graph stats");
    r->complete = 1;
    r->states = s;
    r->edges = e;
    r->depth = d;
  }
  m->results = calloc(len(results), sizeof *m->results);
  if (!m->results)
    return fail(m, "out of memory");
  r->count = len(results);
  r->results = m->results;
  for (size_t i = 0; i < r->count; i++) {
    J *x = at(results, i), *j = field(x, "trace");
    sr_result *y = m->results + i;
    y->name = text(at(m->names, i));
    y->verdict = text(field(x, "verdict"));
    y->reason = text(field(x, "reason"));
    if (!y->reason)
      y->reason = "";
    const char *kind = text(field(at(m->queries, i), "kind"));
    int reach = eq(kind, "reach");
    // A fair CTL* violation may include a path. Other branching ones do not.
    int fair = eq(kind, "ctlstar") && len(field(at(m->queries, i), "fair"));
    if (eq(y->verdict, "Inconclusive")) {
      if (j || !*y->reason)
        return fail(m, "missing inconclusive reason");
      continue;
    }
    if (!g || !eq(y->verdict, j ? (reach ? "Witness" : "Violated")
                                : (reach ? "Unreachable" : "Verified")))
      return fail(m, "invalid verdict");
    if (j) {
      sr_trace *t = calloc(1, sizeof *t);
      if (!t)
        return fail(m, "out of memory");
      y->trace = t;
      t->start = state(m, field(j, "start"));
      if (decode_hops(m, field(j, "prefix"), &t->prefix, &t->prefix_len) ||
          decode_hops(m, field(j, "cycle"), &t->cycle, &t->cycle_len) ||
          (t->cycle_len ? !eq(kind, "ltl") && !fair : eq(kind, "ltl")))
        return fail(m, "malformed trace");
      if (sr_replay(m, o.mode, t))
        return -1;
    }
  }
  return 0;
}
// A full-duplex socket gives each check a private channel. MSG_NOSIGNAL
// avoids changing the host program's process-wide SIGPIPE disposition.
#ifdef _WIN32
static int send_json(Channel fd, J *msg) {
  const char *p = json_object_to_json_string_ext(msg, JSON_C_TO_STRING_PLAIN);
  size_t left = strlen(p);
  DWORD sent;
  while (left) {
    if (!WriteFile(fd, p, (DWORD)(left > 65536 ? 65536 : left), &sent, NULL) ||
        !sent)
      return -1;
    p += sent;
    left -= sent;
  }
  return WriteFile(fd, "\n", 1, &sent, NULL) && sent == 1 ? 0 : -1;
}
static int line_read(char **line, size_t *cap, FILE *stream) {
  size_t n = 0;
  int ch;
  while ((ch = getc(stream)) != EOF) {
    if (n + 2 > *cap) {
      size_t size = *cap ? 2 * (*cap) : 512;
      char *tmp = realloc(*line, size);
      if (!tmp)
        return -1;
      *line = tmp;
      *cap = size;
    }
    (*line)[n++] = (char)ch;
    if (ch == '\n') {
      (*line)[n] = 0;
      return 1;
    }
  }
  return -1;
}
#else
#define line_read getline
#ifdef __APPLE__
#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif
#endif
static int send_json(int fd, J *msg) {
  const char *p = json_object_to_json_string_ext(msg, JSON_C_TO_STRING_PLAIN);
  size_t left = strlen(p);
  while (left) {
    ssize_t n = send(fd, p, left, MSG_NOSIGNAL);
    if (n < 0 && errno == EINTR)
      continue;
    if (n <= 0)
      return -1;
    p += n;
    left -= n;
  }
  return send(fd, "\n", 1, MSG_NOSIGNAL) == 1 ? 0 : -1;
}
#endif
static J *request(sr_model *m, sr_options o) {
  J *j = obj(), *initial = array(), *bounds = obj();
  put(j, "initial", initial);
  for (size_t i = 0; i < len(m->initial); i++)
    append(initial, num(intern(m, text(at(m->initial, i)))));
  put(j, "version", str(VERSION));
  put(j, "mode", str(o.mode == SR_TLC ? "Tlc" : "Terminal"));
  put(j, "limits", bounds);
  const char *keys[] = {"states", "edges", "depth", "product_nodes",
                        "product_edges"};
  const uint64_t limits[] = {o.states, o.edges, o.depth, o.product_nodes,
                             o.product_edges};
  for (size_t i = 0; i < 5; i++)
    if (limits[i])
      put(bounds, keys[i], json_object_new_uint64(limits[i]));
  put(j, "nodes", json_object_get(m->nodes));
  put(j, "queries", json_object_get(m->queries));
  return j;
}
static int exchange(sr_model *m, sr_options o, FILE *stream, Channel fd) {
  J *req = request(m, o);
  int rc = send_json(fd, req);
  drop(req);
  if (rc)
    return fail(m, "could not write request");
  char *line = NULL;
  size_t cap = 0;
  while (line_read(&line, &cap, stream) > 0) {
    J *msg = json_tokener_parse(line);
    if (!eq(text(field(msg, "version")), VERSION)) {
      drop(msg);
      free(line);
      return fail(m, "malformed engine message");
    }
    J *id = field(msg, "expand");
    if (!id) {
      m->response = msg;
      free(line);
      return 0;
    }
    const char *s = state(m, id);
    drop(msg);
    if (!s) {
      free(line);
      return fail(m, "unknown state");
    }
    sr_row row = {.m = m, .source = s, .actions = array()};
    J *reply = obj();
    put(reply, "actions", row.actions);
    rc = truth(m, reply, s, NULL, NULL) || m->next(m->ctx, s, &row) ||
         row.failed;
    if (rc)
      fail(m, "state or transition callback failed");
    else if ((rc = send_json(fd, reply)))
      fail(m, "engine write error");
    drop(reply);
    if (rc) {
      free(line);
      return -1;
    }
  }
  free(line);
  return fail(m, "engine closed without a report");
}
#ifdef _WIN32
// Windows uses separate anonymous pipes. Restrict inheritance to the three
// standard streams so a checker cannot keep unrelated host handles alive.
static const sr_report *run_native(sr_model *m, sr_options o, const char *exe) {
  SECURITY_ATTRIBUTES sa = {sizeof(sa), NULL, TRUE};
  HANDLE rd = NULL, wr = NULL, child_in = NULL, child_out = NULL, err = NULL;
  STARTUPINFOEXW si = {0};
  PROCESS_INFORMATION pi = {0};
  FILE *f = NULL;
  int rc = -1;
  DWORD status = 1;
  SIZE_T bytes = 0;
  int length =
      MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, exe, -1, NULL, 0);
  wchar_t *cmd = calloc((size_t)length + 2, sizeof(wchar_t));
  if (length <= 1 || !cmd || strchr(exe, '"'))
    goto finish;
  cmd[0] = L'"';
  MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, exe, -1, cmd + 1, length);
  cmd[length] = L'"';
  if (!CreatePipe(&child_in, &wr, &sa, 0) ||
      !CreatePipe(&rd, &child_out, &sa, 0) ||
      !SetHandleInformation(wr, HANDLE_FLAG_INHERIT, 0) ||
      !SetHandleInformation(rd, HANDLE_FLAG_INHERIT, 0))
    goto finish;
  if (!DuplicateHandle(GetCurrentProcess(), GetStdHandle(STD_ERROR_HANDLE),
                       GetCurrentProcess(), &err, 0, TRUE,
                       DUPLICATE_SAME_ACCESS))
    goto finish;
  HANDLE pass[] = {child_in, child_out, err};
  InitializeProcThreadAttributeList(NULL, 1, 0, &bytes);
  si.lpAttributeList = malloc(bytes);
  if (!si.lpAttributeList)
    goto finish;
  if (!InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &bytes)) {
    free(si.lpAttributeList);
    si.lpAttributeList = NULL;
    goto finish;
  }
  if (!UpdateProcThreadAttribute(si.lpAttributeList, 0,
                                 PROC_THREAD_ATTRIBUTE_HANDLE_LIST, pass,
                                 sizeof(pass), NULL, NULL))
    goto finish;
  si.StartupInfo.cb = sizeof(si);
  si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
  si.StartupInfo.hStdInput = child_in;
  si.StartupInfo.hStdOutput = child_out;
  si.StartupInfo.hStdError = err;
  if (!CreateProcessW(NULL, cmd, NULL, NULL, TRUE, EXTENDED_STARTUPINFO_PRESENT,
                      NULL, NULL, &si.StartupInfo, &pi))
    goto finish;
  CloseHandle(pi.hThread);
  CloseHandle(child_in);
  child_in = NULL;
  CloseHandle(child_out);
  child_out = NULL;
  int fd = _open_osfhandle((intptr_t)rd, _O_RDONLY | _O_BINARY);
  if (fd < 0)
    goto finish;
  rd = NULL;
  f = _fdopen(fd, "rb");
  if (!f) {
    _close(fd);
    goto finish;
  }
  rc = exchange(m, o, f, wr);
finish:
  if (si.lpAttributeList) {
    DeleteProcThreadAttributeList(si.lpAttributeList);
    free(si.lpAttributeList);
  }
  free(cmd);
  if (f)
    fclose(f);
  if (rd)
    CloseHandle(rd);
  if (wr)
    CloseHandle(wr);
  if (child_in)
    CloseHandle(child_in);
  if (child_out)
    CloseHandle(child_out);
  if (err)
    CloseHandle(err);
  if (pi.hProcess) {
    if (rc)
      TerminateProcess(pi.hProcess, 1);
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &status);
    CloseHandle(pi.hProcess);
  }
  if (rc || status) {
    if (!m->error[0])
      fail(m, "unable to start or run Windows checker");
    return NULL;
  }
  return decode(m, o) ? NULL : &m->report;
}
#else
extern char **environ;
static const sr_report *run_native(sr_model *m, sr_options o, const char *exe) {
  int fd[2];
#ifdef __APPLE__
  int one = 1;
  if (socketpair(AF_UNIX, SOCK_STREAM, 0, fd)) {
    fail(m, strerror(errno));
    return NULL;
  }
  if (fcntl(fd[0], F_SETFD, FD_CLOEXEC) || fcntl(fd[1], F_SETFD, FD_CLOEXEC) ||
      setsockopt(fd[0], SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one)) {
    close(fd[0]);
    close(fd[1]);
    fail(m, "socket setup failed");
    return NULL;
  }
#else
  if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, fd)) {
    fail(m, strerror(errno));
    return NULL;
  }
#endif
  posix_spawn_file_actions_t actions;
  int err = posix_spawn_file_actions_init(&actions);
  pid_t pid;
  if (!err) {
    err = posix_spawn_file_actions_adddup2(&actions, fd[1], STDIN_FILENO);
    if (!err)
      err = posix_spawn_file_actions_adddup2(&actions, fd[1], STDOUT_FILENO);
    if (!err)
      err = posix_spawnp(&pid, exe, &actions, NULL,
                         (char *[]){(char *)exe, NULL}, environ);
    posix_spawn_file_actions_destroy(&actions);
  }
  close(fd[1]);
  if (err) {
    close(fd[0]);
    fail(m, strerror(err));
    return NULL;
  }
  FILE *f = fdopen(fd[0], "r");
  int rc = f ? exchange(m, o, f, fd[0]) : fail(m, strerror(errno));
  if (f)
    fclose(f);
  else
    close(fd[0]);
  if (rc)
    kill(pid, SIGKILL);
  int status;
  pid_t w;
  do {
    w = waitpid(pid, &status, 0);
  } while (w < 0 && errno == EINTR);
  if (rc)
    return NULL;
  if (w < 0 || !WIFEXITED(status) || WEXITSTATUS(status)) {
    fail(m, "engine failed");
    return NULL;
  }
  return decode(m, o) ? NULL : &m->report;
}
#endif
const sr_report *sr_check(sr_model *m, sr_options o) {
  if (!m || m->invalid)
    return NULL;
  reset(m);
  m->error[0] = 0;
  if (!len(m->initial) || !len(m->queries) || (unsigned)o.backend > SR_BOTH ||
      (unsigned)o.mode > SR_TLC) {
    fail(m, "invalid model or options");
    return NULL;
  }
  m->keys = obj();
  m->states = array();
  const char *exe = o.engine ? o.engine
                             : (o.backend == SR_BOTH ? "stateright-both"
                                : o.backend == SR_TL ? "stateright-engine"
                                                     : "stateright-upstream");
  return run_native(m, o, exe);
}
