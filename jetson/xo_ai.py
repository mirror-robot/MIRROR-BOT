"""Tic-tac-toe player. Minimax searches every game, so no training is needed.

A board is a 9-character string, row by row: "X", "O" or " " for empty.
"""
from functools import lru_cache

LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6),
         (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


def winner(board):
    for a, b, c in LINES:
        if board[a] != " " and board[a] == board[b] == board[c]:
            return board[a]
    return None


def other(symbol):
    return "O" if symbol == "X" else "X"


def place(board, cell, symbol):
    return board[:cell] + symbol + board[cell + 1:]


@lru_cache(maxsize=None)
def score(board, turn):
    """Value of the position for the player about to move: >0 win, 0 draw."""
    if winner(board):
        # The previous player just won. More empty cells means a faster loss.
        return -(1 + board.count(" "))
    if " " not in board:
        return 0
    return max(-score(place(board, i, turn), other(turn))
               for i, v in enumerate(board) if v == " ")


def best_move(board, symbol):
    """Cell index 0-8 to play, or None if the game is over."""
    if winner(board) or " " not in board:
        return None
    return max((i for i, v in enumerate(board) if v == " "),
               key=lambda i: -score(place(board, i, symbol), other(symbol)))


if __name__ == "__main__":
    board, turn = " " * 9, "X"
    print("You are X. Cells are numbered 1-9, row by row.")
    while best_move(board, turn) is not None:
        if turn == "X":
            choice = input("Your cell: ").strip()
            if choice not in "123456789" or len(choice) != 1 or board[int(choice) - 1] != " ":
                print("Pick an empty cell, 1-9.")
                continue
            cell = int(choice) - 1
        else:
            cell = best_move(board, turn)
        board, turn = place(board, cell, turn), other(turn)
        print("\n".join("|".join(board[r:r + 3]) for r in (0, 3, 6)), "\n")
    print(f"{winner(board)} wins." if winner(board) else "Draw.")
