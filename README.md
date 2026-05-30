# PacketChess
A strategic online multiplayer chess game in Python.

## Core Features
- **Login/Register System**: Encrypted authentication with persistent user profiles (wins/losses/draws) stored in a local JSON database.
- **Matchmaking**: Queue for a random opponent or create/join private rooms with a code.
- **Full Chess Engine**: Server-side validation for all moves, including checkmate, stalemate, and special moves.
- **Real-time Gameplay**: Board state is synced in real-time with server approval. Includes a resign option.
- **Game End Detection**: The server detects game-ending conditions and displays the result.
- **Match History**: View your last played game move-by-move.

## Prerequisites
pip install pygame chess


## How to Run

**1. Start the Server**:
   You must start the server first to establish the matchmaking lobby and validate game logic.
   ```bash
   python server.py
   ```

**2. Start the Clients**:
   Open a new terminal window for each player and run:
   ```bash
   python client.py
   ```

## Gameplay
- Use the GUI to log in, sign up, and navigate the menus.
- In-game, click a piece to select it, and click a destination square to move.
- The board will automatically orient so your pieces are at the bottom.
