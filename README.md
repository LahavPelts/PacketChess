# PacketChess

Online two-player chess in Python: a multithreaded socket server, a Pygame client, and a custom text protocol with encrypted messages.

![A full game: log in, join the queue, play to checkmate, then replay it from the match history](assets/demo.gif)

![tests](https://github.com/LahavPelts/PacketChess/actions/workflows/tests.yml/badge.svg)

## Features

- **Accounts:** sign up and log in; wins, losses, draws and full match history are saved per player.
- **Matchmaking:** join a public queue, or create a private room with a code and share it with a friend.
- **Server-side rules:** every move is checked on the server with [python-chess](https://python-chess.readthedocs.io/), so a modified client can't cheat.
- **In-game:** legal-move highlights, premoves, castling, en passant, automatic promotion to a queen, draw offers, and resigning at any time.
- **Replays:** browse your past games and step through their moves.
- **Encrypted messages:** everything between client and server is encrypted (see [Security](#security)).

## How it works

```
client.py  (Pygame)  <── TCP, port 5555 ──>  server.py
 ├─ board.py   (what the board looks like)    ├─ one thread per connected player (login + lobby)
 └─ pieces.py  (draws the pieces)             ├─ one thread per game
                                              ├─ chess_logic.py  (move validation)
                                              └─ database.py     (users.json: accounts, stats, history)
```

### Protocol

Every message is plain text, `CODE:payload`, for example:

| Direction | Message | Meaning |
|---|---|---|
| client → server | `SIGNUP:name:password` / `AUTH:name:password` | create an account / log in |
| server → client | `AUTH_OK:wins,losses,draws` / `AUTH_FAIL:01` | login result |
| client → server | `QUEUE`, `CREATE_ROOM:code`, `JOIN_ROOM:code` | find a game |
| server → client | `START_GAME:WHITE` | game starts; you play white |
| client → server | `MOVE:6,4->4,4` | move from row,col to row,col (here e2→e4) |
| server → both | `MOVE_VALID:…` / `OPPONENT_MOVE:…` / `GAME_OVER:…` | game updates |

Errors carry a numeric code, e.g. `AUTH_FAIL:01` (wrong password) or `MOVE_INVALID:05` (illegal move). The full list is at the top of `server.py`.

TCP delivers a stream, not separate messages, so two messages can arrive in one read. Both sides peek at the socket and take exactly one line at a time, which leaves the next message in place.

During a game the server listens to both players at once with `select`, so it notices right away when someone resigns or disconnects, even on the other player's turn.

On the wire, each message is encrypted and sent as one line: `salt.nonce.ciphertext\n`, each part base64-encoded.

## Security

- **Passwords** are stored with **scrypt**, using a random salt for every user, and checked in constant time. Two users with the same password get different hashes. Accounts saved in the old unsalted SHA-256 format still work and are upgraded automatically on their next login.
- **Messages** are encrypted with a key derived from a shared secret (PBKDF2-SHA256, fresh salt per message), using a SHA-256 counter-mode keystream.

**Known limitations (next steps):**
1. The shared secret is in the source code, so anyone with the code can decrypt traffic. A key exchange (e.g. Diffie-Hellman or RSA) would give every session its own key.
2. The custom cipher has no integrity check, so a message could be changed in transit without being detected. Switching to AES-GCM would add authentication.

## Run it

```bash
pip install -r requirements.txt
python server.py      # start the server; it prints your LAN IP
python client.py      # in another terminal, once per player; enter the server IP or press Enter for localhost
```

## Tests

```bash
pip install chess pytest
python -m pytest
```

- `test_server.py` plays against the real server over real sockets: private rooms, a full game, draw offers, resigning, disconnecting, and broken or badly timed messages.
- `test_board.py` plays 200 random games and checks after every move that the client draws exactly what the server's board says.
- `test_database.py` covers accounts, password hashing (including upgrading old accounts), stats, and many players saving at the same moment.
- `test_chess_logic.py` covers move validation.

They run automatically on every push.

## What I learned

<!-- Lahav: add 2–3 things you learned building this, e.g. designing a protocol, handling many clients with threads, keeping the server authoritative. -->
