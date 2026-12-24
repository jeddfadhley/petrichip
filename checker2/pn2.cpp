// pn2: a second, separate safety checker for PetriChip nets.
//
// Written from a draft manual (not in this repository) and sw/petri/netfmt.md alone. It shares no code
// with sw/petri: it reads the .pn text itself and never sees an assembled image.
// Points the documents leave open are marked Qn and listed in QUESTIONS.md.
//
//   c++ -O2 -std=c++17 -o pn2 pn2.cpp
//   ./pn2 net.pn                    report, with a path for every FAIL
//   ./pn2 --batch < list-of-files   one line per net, for compare.py
//   options: --max-states N   --levels (one level per pin per clock, see Q1)
//            --meaning (read `after long N` as one row with a free wait, not as the rows it expands to)
//
// `after long` and `then` were added later, from section 11 of sw/petri/netfmt.md and a note about it,
// by an author who had by then read the assembler. The rest was written before.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>
using namespace std;
typedef uint32_t u32;
typedef uint64_t u64;
typedef long long ll;

// ---- sizes of feat-safe (manual section 1) ----
const int PLACES = 32, ROWS = 40, TIMED = 24, COUNTERS = 8, CHANNELS = 4, PINS = 16;

struct Reject { int line; string why; };

// ---- words of one line ----
struct Tok {
    char kind;          // 'n' name, '0' number, 's' symbol, '$' end of line
    string s;
    ll v = 0;
    bool glued = false; // no space before it
};
static bool name0(char c) { return isalpha((unsigned char)c) || c == '_'; }
static bool name1(char c) { return name0(c) || isdigit((unsigned char)c) || c == '.'; }

static vector<Tok> words(const string &l, int line) {
    vector<Tok> out;
    size_t i = 0;
    bool glued = false;
    while (i < l.size() && l[i] != '#') {
        char c = l[i];
        if (c == ' ' || c == '\t' || c == '\r') { i++; glued = false; continue; }
        Tok t;
        t.glued = glued;
        size_t j = i;
        if (name0(c)) {
            while (j < l.size() && name1(l[j])) j++;
            t.kind = 'n';
        } else if (isdigit((unsigned char)c)) {
            t.kind = '0';
            int base = 10;
            if (c == '0' && i + 2 < l.size() && l[i + 1] == 'x' && isxdigit((unsigned char)l[i + 2])) { base = 16; j += 2; }
            while (j < l.size() && (base == 16 ? isxdigit((unsigned char)l[j]) : isdigit((unsigned char)l[j]))) {
                int d = isdigit((unsigned char)l[j]) ? l[j] - '0' : tolower(l[j]) - 'a' + 10;
                if (__builtin_mul_overflow(t.v, (ll)base, &t.v) || __builtin_add_overflow(t.v, (ll)d, &t.v)) throw Reject{line, "number too large"};
                j++;
            }
        } else {
            static const char *syms[] = {"->", "==", "!=", "=", "*", "{", "}", "@", ",", "+", "-", "/", "(", ")"};
            for (const char *s : syms)
                if (l.compare(i, strlen(s), s) == 0) { j = i + strlen(s); break; }
            if (j == i) throw Reject{line, string("character not in the language: '") + c + "'"};
            t.kind = 's';
        }
        t.s = l.substr(i, j - i);
        out.push_back(t);
        i = j;
        glued = true;
    }
    Tok e; e.kind = '$'; e.s = "end of line";
    out.push_back(e);
    return out;
}

// ---- the net ----
enum { ANY, HIGH, LOW, RISE, FALL };            // pin guard
enum { NODATA, BIT1, BIT0, EMPTY };             // data guard
enum { NOCTR, RELOAD, DEC, INC };               // counter action
struct Row {
    int line; string text;
    u32 in = 0, out = 0, read = 0, inhibit = 0;
    vector<pair<int, int>> pinGuard;            // pin index, level
    int zeroCtr = -1; bool zeroWant = false;    // counter guard
    int data = NODATA, chan = -1;
    bool load = false, chanAct = false;
    vector<int> pinAct;                         // pin index per slot
    int ctr = -1, ctrAct = NOCTR;
    ll delay = 0; int slot = -1;
    bool isLong = false;                        // `after long`, N past one DELAY
    string part;                                // which row of an expansion this is
    bool needsWorld() const { return !pinGuard.empty() || data != NODATA || load; }
};
struct Group { u32 mask; };
struct Net {
    vector<string> place; u32 start = 0;
    vector<Row> rows;
    vector<string> ctrName = vector<string>(COUNTERS);
    vector<int> reload = vector<int>(COUNTERS, 0);
    vector<vector<u32>> mutexes; vector<string> mutexText;
    bool hasHome = false; u32 home = 0;
    vector<u32> terminal;
};

static const set<string> RESERVED = {"when", "after", "do", "and", "not", "net", "place", "pin", "chan", "counter", "const",
    "mutex", "home", "terminal", "high", "low", "rise", "fall", "toggle", "release", "data", "od", "bit1", "bit0", "empty",
    "reload", "dec", "inc", "load", "shift", "push", "then", "long"};

struct Reader {
    Net net;
    bool meaning = false;                       // read `after long N` as one plain row with a free wait
    u32 rest = 0;                               // `after long` places that are marked while nothing waits
    struct Hop { u32 bit, in, out; };
    vector<Hop> hops;                           // places between two `then` groups
    map<string, ll> consts;
    map<string, int> places, pins, chans, ctrs;
    set<int> ctrUsed;
    map<int, int> ctrReloadBy;                  // index -> reload already given
    string scope;                               // "" or "NAME."

    // cursor over one line
    vector<Tok> t; size_t p = 0; int line = 0;
    [[noreturn]] void bad(const string &w) { throw Reject{line, w}; }
    const Tok &cur() { return t[p]; }
    bool is(const char *s) { return t[p].kind != '$' && t[p].kind != '0' && t[p].s == s; }
    bool eat(const char *s) { if (is(s)) { p++; return true; } return false; }
    void need(const char *s) { if (!eat(s)) bad(string("expected '") + s + "', found '" + cur().s + "'"); }
    void end() { if (cur().kind != '$') bad("unexpected '" + cur().s + "'"); }
    string name() {
        if (cur().kind != 'n') bad("expected a name, found '" + cur().s + "'");
        if (RESERVED.count(cur().s)) bad("'" + cur().s + "' is a word of the language, not a name");
        return t[p++].s;
    }
    // Two words side by side ("2Q", "A*B") are not two items of a list.
    void apart() { if (cur().kind != '$' && cur().glued) bad("missing space before '" + cur().s + "'"); }

    template <class M> auto find(const M &m, const string &n, const char *what) {
        auto i = m.find(scope + n);             // local first, then global (8.5)
        if (i == m.end()) i = m.find(n);
        if (i == m.end()) bad(string("unknown ") + what + " '" + n + "'");
        return i->second;
    }
    template <class M> int global(const M &m, const string &n, const char *what) {
        auto i = m.find(n);                     // pins and channels are always global
        if (i == m.end()) bad(string("unknown ") + what + " '" + n + "'");
        return i->second;
    }

    // ---- expressions (8.4) ----
    ll factor() {
        if (eat("-")) { ll v = factor(), r; if (__builtin_sub_overflow(0LL, v, &r)) bad("number too large"); return r; }
        if (eat("(")) { ll v = expr(); need(")"); return v; }
        if (cur().kind == '0') return t[p++].v;
        if (cur().kind == 'n') return find(consts, name(), "constant");
        bad("expected a number, found '" + cur().s + "'");
    }
    ll term() {
        ll v = factor();
        for (;;) {
            if (eat("/")) {
                ll d = factor();
                if (d == 0) bad("division by zero");
                ll q = v / d;
                if (v % d != 0 && ((v < 0) != (d < 0))) q--;                             // rounds down
                v = q;
                continue;
            }
            bool joined = cur().kind == 'n' && cur().glued && t[p - 1].kind == '0';      // 2Q is 2*Q (Q6)
            if (!joined && !eat("*")) return v;
            if (__builtin_mul_overflow(v, factor(), &v)) bad("number too large");
        }
    }
    ll expr() {
        ll v = term();
        for (;;) {
            if (eat("+")) { if (__builtin_add_overflow(v, term(), &v)) bad("number too large"); }
            else if (eat("-")) { if (__builtin_sub_overflow(v, term(), &v)) bad("number too large"); }
            else return v;
        }
    }
    int index(const char *what, ll limit) {
        ll v = expr();
        if (v < 0 || v >= limit) bad(string(what) + " out of range");
        return (int)v;
    }
    template <class M, class V> void declare(M &m, const string &n, V v) {
        if (!m.insert({n, v}).second) bad("'" + n + "' is declared twice");
    }

    // ---- declarations (8.2) ----
    void placeLine() {
        do {
            string n = scope + name();
            if (net.place.size() == PLACES) bad("more than 32 places");
            declare(places, n, (int)net.place.size());
            if (is("*") && cur().glued) { p++; net.start |= 1u << net.place.size(); }
            net.place.push_back(n);
            apart();
        } while (cur().kind != '$');
    }
    void pinLine() {
        string n = name(); need("=");
        int i = index("pin", PINS);
        if (cur().kind == 'n') {
            if (cur().s != "z" && cur().s != "high" && cur().s != "low" && cur().s != "z1") bad("bad start level '" + cur().s + "'");
            p++;
        }
        declare(pins, n, i);
    }
    void chanLine() {
        string n = name(); need("=");
        int i = index("channel", CHANNELS);
        bool in = false, order = false, bridge = false;
        while (cur().kind == 'n') {
            if (!in && eat("in")) { global(pins, name(), "pin"); in = true; }
            else if (!order && (eat("lsb") || eat("msb"))) order = true;
            else if (!bridge && eat("bridge")) bridge = true;
            else bad("bad channel option '" + cur().s + "'");
        }
        declare(chans, n, i);
    }
    void counterLine() {
        string n = scope + name();
        int i = -1;
        if (eat("=")) i = index("counter", COUNTERS);
        else {
            for (int k = 0; k < COUNTERS && i < 0; k++) if (!ctrUsed.count(k)) i = k;    // lowest free so far (Q7)
            if (i < 0) bad("no free counter");
        }
        int r = 0;
        if (eat("reload")) r = index("reload value", 256);
        if (ctrReloadBy.count(i) && ctrReloadBy[i] != r) bad("counter " + to_string(i) + " is given two reload values");  // Q8
        ctrReloadBy[i] = r;
        ctrUsed.insert(i);
        declare(ctrs, n, i);
        net.reload[i] = r;
        net.ctrName[i] += (net.ctrName[i].empty() ? "" : "/") + n;
    }
    // Properties name places that may be declared further down, so they are read last.
    u32 group(size_t *size = nullptr) {
        need("{");
        u32 m = 0; size_t k = 0;
        while (!is("}")) {
            if (k) apart();
            m |= 1u << find(places, name(), "place");
            k++;
        }
        need("}");
        if (size) *size = k;
        return m;
    }
    void mutexLine(const string &src) {
        vector<u32> g;
        while (is("{")) {
            size_t k; g.push_back(group(&k));
            if (!k) bad("an empty group can never hold a token, so it checks nothing");   // Q9
        }
        end();
        if (g.size() < 2) bad("a mutex needs at least two groups");
        net.mutexes.push_back(g);
        net.mutexText.push_back(src);
    }

    // ---- rows (8.3) ----
    u32 side() {
        if (eat("-")) return 0;
        u32 m = 0;
        do { m |= 1u << find(places, name(), "place"); } while (cur().kind == 'n' && !RESERVED.count(cur().s));
        return m;
    }
    void useChan(Row &r, const string &n) {
        int c = global(chans, n, "channel");
        if (r.chan >= 0 && r.chan != c) bad("two channels in one row");
        r.chan = c;
    }
    int tests = 0;
    void guard(Row &r) {
        if (eat("not")) {
            r.inhibit |= 1u << find(places, name(), "place");
            if (++tests > 2) bad("more than 2 test arcs");
            return;
        }
        string n = name();
        static const map<string, int> lv = {{"high", HIGH}, {"low", LOW}, {"rise", RISE}, {"fall", FALL}};
        static const map<string, int> dg = {{"bit1", BIT1}, {"bit0", BIT0}, {"empty", EMPTY}};
        if (cur().kind == 'n' && lv.count(cur().s)) {
            r.pinGuard.push_back({global(pins, n, "pin"), lv.at(t[p++].s)});
            if (r.pinGuard.size() > 2) bad("more than 2 pin guards");
        } else if (cur().kind == 'n' && dg.count(cur().s)) {
            if (r.data) bad("second data guard");
            r.data = dg.at(t[p++].s);
            useChan(r, n);
        } else if (is("==") || is("!=")) {
            if (cur().glued || t[p + 1].glued) bad("bad guard: put spaces around " + cur().s);
            if (r.zeroCtr >= 0) bad("second counter guard");
            r.zeroWant = t[p++].s == "==";
            if (cur().s != "0") bad("a counter is compared with 0 only");
            p++;
            if (cur().kind == 'n') apart();
            r.zeroCtr = find(ctrs, n, "counter");
        } else {
            r.read |= 1u << find(places, n, "place");
            if (++tests > 2) bad("more than 2 test arcs");
        }
    }
    void action(Row &r) {
        static const map<string, int> ca = {{"reload", RELOAD}, {"dec", DEC}, {"inc", INC}};
        if (cur().kind == 'n' && ca.count(cur().s)) {
            if (r.ctrAct) bad("second counter action");
            r.ctrAct = ca.at(t[p++].s);
            r.ctr = find(ctrs, name(), "counter");
            return;
        }
        if (is("load") || is("shift") || is("push")) {
            if (r.chanAct) bad("second data action");
            r.chanAct = true;
            r.load = is("load");
            p++;
            useChan(r, name());
            return;
        }
        int pin = global(pins, name(), "pin");
        if (eat("data") || eat("od")) useChan(r, name());
        else if (!(eat("high") || eat("low") || eat("toggle") || eat("release"))) bad("bad action '" + cur().s + "'");
        r.pinAct.push_back(pin);                // the same pin twice is a clash, not a syntax error (Q4)
        if (r.pinAct.size() > 2) bad("more than 2 pin actions");
    }
    void rowLine(const string &src) {
        Row r; r.line = line; r.text = src; tests = 0;
        if (eat("@")) {
            if (cur().kind == '$' || !cur().glued) bad("bad slot");
            r.slot = index("slot", ROWS);
        }
        r.in = side();
        need("->");
        r.out = side();
        bool w = false, a = false, d = false;
        vector<Row> chain;                      // the groups after each `then`
        while (cur().kind != '$') {
            if (!w && eat("when")) {
                w = true;
                do guard(r); while (eat(",") || eat("and"));
            } else if (!a && eat("after")) {
                a = true;
                bool asLong = eat("long");
                if (asLong) apart();
                r.delay = expr();
                if (r.delay < 0 || r.delay > (asLong ? 16777215 : 65535)) bad("delay does not fit");
                r.isLong = r.delay > 65535;
            } else if (!d && eat("do")) {
                d = true;
                do action(r); while (eat(","));
                while (eat("then")) {
                    Row c; c.line = line; c.text = src; c.part = "then " + to_string(chain.size() + 1);
                    do action(c); while (eat(","));
                    chain.push_back(c);
                }
            } else bad("unexpected '" + cur().s + "'");
        }
        for (auto &g : r.pinGuard) if (r.delay && g.second >= RISE) bad("edge guard with a delay");
        // `do A then B`: B is one more undelayed row, and the token waits between them in a place of its own
        const u32 in = r.in, out = r.out;
        for (size_t i = 0; i < chain.size(); i++) {
            u32 bit = helper(in, "then");
            hops.push_back({bit, in, out});
            (i ? chain[i - 1] : r).out = bit;
            chain[i].in = bit; chain[i].out = out;
        }
        if (r.isLong && !meaning) longWait(r); else net.rows.push_back(r);
        net.rows.insert(net.rows.end(), chain.begin(), chain.end());
    }
    u32 helper(u32 near, const char *tag) {
        size_t i = net.place.size();
        if (i == PLACES) bad("no place left for this row");
        string n = (near ? net.place[__builtin_ctz(near)] : string("row")) + "~" + tag, m = n;
        for (int k = 2; places.count(m); k++) m = n + to_string(k);
        places[m] = (int)i; net.place.push_back(m);
        return 1u << i;
    }
    // netfmt section 11: start, tick, the row itself, one cancel for each condition, and maybe `again` (finish)
    void longWait(Row r) {
        if (r.zeroCtr >= 0 || r.data || r.load) bad("after long takes no load, counter guard or data guard");
        for (auto &g : r.pinGuard) if (g.second >= RISE) bad("after long takes no edge guard");
        if (!r.in) bad("after long needs an IN place");
        const u32 must = r.in | r.read;
        if (__builtin_popcount(must) + __builtin_popcount(r.inhibit) > 2) bad("after long takes at most 2 places in all");
        // 2 + c(K+1) + J = N + 1 with c, J >= 1 and J+1 <= 65535: the fewest ticks, then the longest tick (Q20)
        ll left = r.delay - 1, c = max(1LL, (left - 65534 + 65535) / 65536), K = min(65535LL, (left - 1) / c - 1), J = left - c * (K + 1);
        if (K < 1 || J < 1 || J > 65534 || c > 255) bad("after long cannot be split");
        int n = -1;
        for (int k = 0; k < COUNTERS && n < 0; k++) if (!ctrUsed.count(k)) n = k;
        if (n < 0) bad("no free counter");
        ctrUsed.insert(n); net.reload[n] = (int)c;
        net.ctrName[n] = net.place[__builtin_ctz(r.in)] + "~n" + to_string(n);
        u32 idle = helper(r.in, "rest"), busy = helper(r.in, "wait");
        net.start |= idle; rest |= idle;
        Row b; b.line = r.line; b.text = r.text;                                         // the conditions, watched
        Row start = b; start.part = "wait starts"; start.in = idle; start.out = busy;
        start.read = must; start.inhibit = r.inhibit; start.pinGuard = r.pinGuard; start.ctr = n; start.ctrAct = RELOAD;
        Row tick = start; tick.part = "wait goes on"; tick.in = tick.out = busy; tick.ctrAct = DEC; tick.delay = K; tick.zeroCtr = n;
        net.rows.push_back(start); net.rows.push_back(tick);
        Row cancel = b; cancel.part = "wait is dropped"; cancel.in = busy; cancel.out = idle;
        Row again = tick; again.part = "wait starts afresh"; again.ctrAct = RELOAD; again.delay = J + 1; again.zeroWant = true;
        const u32 token = r.in;
        r.in |= busy; r.out |= idle; r.zeroCtr = n; r.zeroWant = true; r.delay = J;
        contested.push_back({net.rows.size(), token, again});
        net.rows.push_back(r);
        for (int i = 0; i < PLACES; i++) {
            if (must >> i & 1) { Row x = cancel; x.inhibit = 1u << i; net.rows.push_back(x); }
            if (r.inhibit >> i & 1) { Row x = cancel; x.read = 1u << i; net.rows.push_back(x); }
        }
        set<pair<int, int>> seen;
        for (auto &g : r.pinGuard) if (seen.insert(g).second) { Row x = cancel; x.pinGuard = {{g.first, g.second == HIGH ? LOW : HIGH}}; net.rows.push_back(x); }
    }
    struct Contested { size_t row; u32 token; Row again; };
    vector<Contested> contested;
    // Rows added by the expansions belong to the properties the author wrote.
    void finish() {
        // another row takes the token too: on the clock the wait is due it may win, and the wait starts afresh
        const size_t written = net.rows.size();
        for (auto &l : contested) for (size_t i = 0; i < written; i++)
            if (i != l.row && (net.rows[i].in & l.token)) { net.rows.push_back(l.again); break; }
        for (auto &m : net.mutexes) for (auto &h : hops) {
            bool arrived = false;
            for (u32 g : m) arrived = arrived || (g & h.out);
            for (u32 &g : m) if (g & (arrived ? h.out : h.in)) g |= h.bit;
        }
        net.home |= rest;
        for (u32 &x : net.terminal) x |= rest;
    }

    // Slots matter only for whether the net fits: results hold for any slot order.
    void fit() {
        set<int> taken;
        int timed = 0, loose = 0;
        for (auto &r : net.rows) {
            line = r.line;
            if (r.slot < 0) { (r.delay ? timed : loose)++; continue; }
            if (r.delay && r.slot >= TIMED) bad("a delayed row needs a timed slot");
            if (!taken.insert(r.slot).second) bad("slot used twice");
        }
        int freeTimed = 0;
        for (int s = 0; s < TIMED; s++) freeTimed += !taken.count(s);
        line = 0;
        if (timed > freeTimed) bad("more delayed rows than timed slots");
        if (timed + loose + (int)taken.size() > ROWS) bad("more rows than slots");
    }

    struct Later { int line; string scope, src; vector<Tok> t; };
    Net read(istream &f) {
        string s;
        vector<Later> later;
        for (int n = 1; getline(f, s); n++) {
            line = n; t = words(s, n); p = 0;
            if (cur().kind == '$') continue;
            string src = s.substr(0, s.find('#'));
            size_t a = src.find_first_not_of(" \t\r"), b = src.find_last_not_of(" \t\r");
            src = src.substr(a, b - a + 1);
            if (eat("const")) { string c = scope + name(); need("="); ll v = expr(); end(); declare(consts, c, v); }
            else if (eat("net")) { scope = name() + "."; end(); }                        // same name again reopens it (Q10)
            else if (eat("place")) placeLine();
            else if (eat("pin")) { pinLine(); end(); }
            else if (eat("chan")) { chanLine(); end(); }
            else if (eat("counter")) { counterLine(); end(); }
            else later.push_back({n, scope, src, t});
        }
        for (auto &l : later) {
            line = l.line; scope = l.scope; t = l.t; p = 0;
            if (eat("mutex")) mutexLine(l.src);
            else if (eat("home")) {
                if (net.hasHome) bad("second home line");
                net.hasHome = true; net.home = group(); end();
            } else if (eat("terminal")) {
                do net.terminal.push_back(group()); while (is("{"));
                end();
            } else rowLine(l.src);
        }
        finish();
        fit();
        if (!net.hasHome) net.home = net.start;
        return net;
    }
};

// ---- the search ----
struct State { u32 mark; u64 ctr; bool operator==(const State &o) const { return mark == o.mark && ctr == o.ctr; } };
enum { PASS, FAIL, INCOMPLETE };
struct Finding { int verdict = PASS; u32 at = 0; u64 fire = 0; string what; };   // state, and the rows of the bad clock

struct Search {
    const Net &net;
    bool levels; size_t bound;
    vector<State> st; vector<u32> from; vector<u64> by;       // parent and rows fired, for paths
    vector<u32> table; size_t maskT = 0;
    vector<u32> edge; vector<size_t> edgeAt;
    bool full = true, edgesFull = true;
    size_t waits = 0, dead = 0;
    Finding safe, pin, ctr, chan, stuck, home;
    vector<Finding> mutex;
    vector<char> possible; vector<vector<char>> together;     // rows that can fire on one clock

    Search(const Net &n, bool lv, size_t b) : net(n), levels(lv), bound(b), mutex(n.mutexes.size()) {
        size_t R = net.rows.size();
        possible.resize(R); together.assign(R, vector<char>(R, 0));
        for (size_t i = 0; i < R; i++) possible[i] = net.rows[i].in != 0 && inputsAgree(net.rows[i], net.rows[i]);  // Q2, Q3
        for (size_t i = 0; i < R; i++) for (size_t j = 0; j < R; j++)
            together[i][j] = i != j && !(net.rows[i].in & net.rows[j].in) && (!levels || inputsAgree(net.rows[i], net.rows[j]));
        table.assign(1 << 12, 0); maskT = table.size() - 1;
    }
    // Can one set of input levels, data bits and queue contents satisfy both rows?
    static bool inputsAgree(const Row &a, const Row &b) {
        auto one = [](int l) { return l == HIGH || l == RISE; };
        for (auto &x : a.pinGuard) for (auto &y : b.pinGuard) if (x.first == y.first && one(x.second) != one(y.second)) return false;
        if (a.chan >= 0 && a.chan == b.chan) {
            if ((a.data == BIT1 && b.data == BIT0) || (a.data == BIT0 && b.data == BIT1)) return false;
            if ((a.data == EMPTY && b.load) || (b.data == EMPTY && a.load)) return false;
        }
        return true;
    }
    static u64 mix(const State &s) {
        u64 h = (s.ctr ^ (u64)s.mark * 0x9E3779B97F4A7C15ull) * 0xD6E8FEB86659FD93ull;
        h ^= h >> 32; h *= 0xD6E8FEB86659FD93ull; return h ^ h >> 29;
    }
    // number of the state, or -1 when the bound stops a new one
    ll visit(const State &s, u32 parent, u64 fire) {
        size_t i = mix(s) & maskT;
        while (table[i]) { if (st[table[i] - 1] == s) return table[i] - 1; i = (i + 1) & maskT; }
        if (st.size() >= bound) { full = false; return -1; }
        st.push_back(s); from.push_back(parent); by.push_back(fire);
        table[i] = (u32)st.size();
        if (st.size() * 2 > table.size()) {
            table.assign(table.size() * 2, 0); maskT = table.size() - 1;
            for (size_t k = 0; k < st.size(); k++) { size_t j = mix(st[k]) & maskT; while (table[j]) j = (j + 1) & maskT; table[j] = (u32)k + 1; }
        }
        return (ll)st.size() - 1;
    }
    static int value(u64 c, int i) { return c >> (8 * i) & 255; }
    bool enabled(const Row &r, const State &s) const {
        if ((r.in & s.mark) != r.in || (r.read & s.mark) != r.read || (r.inhibit & s.mark)) return false;
        return r.zeroCtr < 0 || (value(s.ctr, r.zeroCtr) == 0) == r.zeroWant;
    }
    static void note(Finding &f, u32 at, u64 fire, const string &what) { if (f.verdict == PASS) { f.verdict = FAIL; f.at = at; f.fire = fire; f.what = what; } }
    string placeOf(u32 m) const { return net.place[__builtin_ctz(m)]; }

    u64 act(u64 c, const Row &r) const {
        int v = value(c, r.ctr);
        v = r.ctrAct == RELOAD ? net.reload[r.ctr] : r.ctrAct == DEC ? (v - 1) & 255 : (v + 1) & 255;
        return (c & ~(255ull << (8 * r.ctr))) | (u64)v << (8 * r.ctr);
    }
    // Every set of enabled rows that share no IN place may fire on one clock, because waits and inputs are free.
    void sets(u32 at, const State &s, const vector<int> &en, size_t k, vector<int> &chosen, u64 fire, u32 in, u32 out) {
        if (k == en.size()) { if (fire) land(at, s, chosen, fire, (s.mark & ~in) | out); return; }
        sets(at, s, en, k + 1, chosen, fire, in, out);
        int r = en[k];
        for (int c : chosen) if (!together[c][r]) return;
        chosen.push_back(r);
        sets(at, s, en, k + 1, chosen, fire | 1ull << r, in | net.rows[r].in, out | net.rows[r].out);
        chosen.pop_back();
    }
    void land(u32 at, const State &s, const vector<int> &chosen, u64 fire, u32 mark) {
        // Two actions on one counter: one of them happens. Slot order is ignored, so try each.
        vector<u64> cs(1, s.ctr);
        for (int c = 0; c < COUNTERS; c++) {
            vector<int> who;
            for (int r : chosen) if (net.rows[r].ctrAct && net.rows[r].ctr == c) who.push_back(r);
            if (who.empty()) continue;
            vector<u64> next;
            for (u64 v : cs) for (int r : who) next.push_back(act(v, net.rows[r]));
            cs.swap(next);
        }
        for (u64 c : cs) { ll n = visit({mark, c}, at, fire); if (n >= 0) edge.push_back((u32)n); }
    }
    void look(u32 at) {
        const State s = st[at];
        vector<int> en;
        bool wait = true;
        for (size_t i = 0; i < net.rows.size(); i++)
            if (possible[i] && enabled(net.rows[i], s)) { en.push_back((int)i); wait = wait && net.rows[i].needsWorld(); }
        for (size_t m = 0; m < net.mutexes.size(); m++) {
            int held = 0;
            for (u32 g : net.mutexes[m]) held += (g & s.mark) != 0;
            if (held > 1) note(mutex[m], at, 0, "two groups hold tokens");
        }
        if (en.empty()) {
            dead++;
            if (find(net.terminal.begin(), net.terminal.end(), s.mark) == net.terminal.end()) note(stuck, at, 0, "no row can ever fire");
        } else if (wait) waits++;
        for (size_t a = 0; a < en.size(); a++) {
            const Row &x = net.rows[en[a]];
            u64 fx = 1ull << en[a];
            if (u32 o = x.out & s.mark & ~x.in) note(safe, at, fx, "a token arrives at " + placeOf(o) + ", which keeps its token");
            if (x.pinAct.size() == 2 && x.pinAct[0] == x.pinAct[1]) note(pin, at, fx, "one row acts twice on pin " + to_string(x.pinAct[0]));
            for (size_t b = a + 1; b < en.size(); b++) {
                if (!together[en[a]][en[b]]) continue;
                const Row &y = net.rows[en[b]];
                u64 f = fx | 1ull << en[b];
                if (u32 o = x.out & y.out) note(safe, at, f, "two tokens arrive at " + placeOf(o));
                for (int i : x.pinAct) for (int j : y.pinAct) if (i == j) note(pin, at, f, "two rows act on pin " + to_string(i));
                if (x.ctrAct && y.ctrAct && x.ctr == y.ctr) note(ctr, at, f, "two rows act on counter " + net.ctrName[x.ctr]);
                if (x.chanAct && y.chanAct && x.chan == y.chan) note(chan, at, f, "two rows act on channel " + to_string(x.chan));
            }
        }
        vector<int> chosen;
        size_t mark = edge.size();
        sets(at, s, en, 0, chosen, 0, 0, 0);
        sort(edge.begin() + mark, edge.end());
        edge.erase(unique(edge.begin() + mark, edge.end()), edge.end());
        if (edge.size() > 400000000u) { edgesFull = false; edge.clear(); }
    }
    void run() {
        visit({net.start, 0}, 0, 0);            // counters are 0 after reset (section 6)
        for (size_t i = 0; i < st.size(); i++) { edgeAt.push_back(edge.size()); look((u32)i); if (!full) break; }
        edgeAt.push_back(edge.size());
        if (full && edgesFull) homeCheck();
        else home.verdict = INCOMPLETE;
        if (!full) {
            for (Finding *f : {&safe, &pin, &ctr, &chan, &stuck}) if (f->verdict == PASS) f->verdict = INCOMPLETE;
            for (auto &f : mutex) if (f.verdict == PASS) f.verdict = INCOMPLETE;
        }
    }
    void homeCheck() {                          // walk the arrows backwards from every state with the home marking
        size_t N = st.size();
        vector<size_t> at(N + 1, 0);
        for (u32 e : edge) at[e + 1]++;
        for (size_t i = 0; i < N; i++) at[i + 1] += at[i];
        vector<u32> back(edge.size()); vector<size_t> pos(at.begin(), at.end() - 1);
        for (size_t i = 0; i < N; i++) for (size_t e = edgeAt[i]; e < edgeAt[i + 1]; e++) back[pos[edge[e]]++] = (u32)i;
        vector<char> ok(N, 0); vector<u32> todo;
        for (size_t i = 0; i < N; i++) if (st[i].mark == net.home) { ok[i] = 1; todo.push_back((u32)i); }
        while (!todo.empty()) {
            u32 x = todo.back(); todo.pop_back();
            for (size_t e = at[x]; e < at[x + 1]; e++) if (!ok[back[e]]) { ok[back[e]] = 1; todo.push_back(back[e]); }
        }
        for (size_t i = 0; i < N; i++) if (!ok[i]) { note(home, (u32)i, 0, "home cannot be reached from here"); break; }
    }

    // ---- printing ----
    string show(const State &s) const {
        string o = "{";
        for (size_t i = 0; i < net.place.size(); i++) if (s.mark >> i & 1) o += (o.size() > 1 ? " " : "") + net.place[i];
        o += "}";
        for (int c = 0; c < COUNTERS; c++) if (!net.ctrName[c].empty()) o += " " + net.ctrName[c] + "=" + to_string(value(s.ctr, c));
        return o;
    }
    string fired(u64 f) const {
        string o;
        for (size_t i = 0; i < net.rows.size(); i++) if (f >> i & 1) o += (o.empty() ? "" : "  AND  ") + ("line " + to_string(net.rows[i].line)) + (net.rows[i].part.empty() ? "" : " (" + net.rows[i].part + ")") + ": " + net.rows[i].text;
        return o;
    }
    vector<u32> path(u32 at) const { vector<u32> v; for (;; at = from[at]) { v.push_back(at); if (!at) break; } reverse(v.begin(), v.end()); return v; }
    void print(const Finding &f, const string &title) const {
        static const char *w[] = {"PASS", "FAIL", "INCOMPLETE"};
        printf("%-10s %s\n", w[f.verdict], title.c_str());
        if (f.verdict != FAIL) return;
        vector<u32> v = path(f.at);
        printf("           start    %s\n", show(st[0]).c_str());
        for (size_t i = 1; i < v.size(); i++) printf("           %-8zu %s\n                    -> %s\n", i, fired(by[v[i]]).c_str(), show(st[v[i]]).c_str());
        if (f.fire) printf("           then     %s\n", fired(f.fire).c_str());
        printf("           so       %s\n", f.what.c_str());
    }
    bool ok() const {
        for (const Finding *f : {&safe, &pin, &ctr, &chan, &stuck, &home}) if (f->verdict) return false;
        for (auto &f : mutex) if (f.verdict) return false;
        return true;
    }
};

int main(int argc, char **argv) {
    bool batch = false, levels = false, meaning = false; size_t bound = 10000000; vector<string> files;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "--batch") batch = true;
        else if (a == "--levels") levels = true;
        else if (a == "--meaning") meaning = true;
        else if (a == "--max-states" && i + 1 < argc) bound = stoull(argv[++i]);
        else files.push_back(a);
    }
    if (batch) { string l; while (getline(cin, l)) if (!l.empty()) files.push_back(l); }
    if (files.empty()) { fprintf(stderr, "usage: pn2 [--levels] [--max-states N] net.pn ... | --batch\n"); return 2; }
    int bad = 0;
    for (auto &f : files) {
        ifstream in(f, ios::binary);
        if (!in) { printf("%s: cannot open\n", f.c_str()); bad = 2; continue; }
        try {
            Reader rd; rd.meaning = meaning;
            Net n = rd.read(in);
            Search s(n, levels, bound);
            s.run();
            if (!s.ok()) bad = max(bad, 1);
            if (batch) {
                const char *c = "PFI";
                printf("%s\tACCEPT\t%zu\t%zu\t%zu\t%c%c%c%c%c%c\t", f.c_str(), s.st.size(), s.dead, s.waits, c[s.safe.verdict], c[s.pin.verdict],
                       c[s.ctr.verdict], c[s.chan.verdict], c[s.stuck.verdict], c[s.home.verdict]);
                for (auto &m : s.mutex) printf("%c", c[m.verdict]);
                printf("\n");
                continue;
            }
            printf("%s\nstates %zu%s, dead states %zu, pin waits %zu\n", f.c_str(), s.st.size(), s.full ? "" : " (stopped at the bound)", s.dead, s.waits);
            s.print(s.safe, "no token arrives at a full place");
            s.print(s.pin, "no two actions on one pin");
            s.print(s.ctr, "no two rows on one counter");
            s.print(s.chan, "no two rows on one channel");
            for (size_t i = 0; i < s.mutex.size(); i++) s.print(s.mutex[i], n.mutexText[i]);
            s.print(s.stuck, "no deadlock");
            s.print(s.home, "home can always be reached again");
        } catch (Reject &r) {
            bad = max(bad, 1);
            if (batch) printf("%s\tREJECT\t%d\t%s\n", f.c_str(), r.line, r.why.c_str());
            else printf("%s\nREJECTED, line %d: %s\n", f.c_str(), r.line, r.why.c_str());
        }
    }
    return bad;
}
