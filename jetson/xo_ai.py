"""Tic-tac-toe player. Minimax searches every game, so no training is needed.

A board is a 9-character string, row by row: "X", "O" or " " for empty.
"""
from functools import lru_cache

LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6),
         (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


PREFER = (1, 0, 1, 0, 2, 0, 1, 0, 1)      # per cell: centre 2, corners 1, edges 0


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
    # Equal scores: prefer the centre, then corners, then edges (looks more natural).
    return max((i for i, v in enumerate(board) if v == " "),
               key=lambda i: (-score(place(board, i, symbol), other(symbol)), PREFER[i]))


def coord(cell):
    """Cell index 0-8 -> 'RC' with row and column from 1, as the arm's sketch names them:
    top-left '11', top-middle '12', centre '22', bottom-right '33'."""
    row, col = divmod(cell, 3)
    return "%d%d" % (row + 1, col + 1)


def cell_of(text):
    """'RC' -> cell index 0-8. Raises ValueError for anything else."""
    text = text.strip()
    if len(text) != 2 or not all(c in "123" for c in text):
        raise ValueError("a square is two digits, row then column, each 1-3 (like 22 or 12)")
    return (int(text[0]) - 1) * 3 + int(text[1]) - 1


def best_move_coord(board, symbol):
    """The move as 'RC' (see coord), or None when the game is over."""
    cell = best_move(board, symbol)
    return None if cell is None else coord(cell)


def board_lines(board):
    return "\n".join(" ".join(board[r:r + 3].replace(" ", ".")) for r in (0, 3, 6))


if __name__ == "__main__":
    # Grid mode: you are X. Type a square as row+column, e.g. 22 = centre, 12 = top middle.
    board, turn = " " * 9, "X"
    print("You are X. Squares are row+column from 1: 11 12 13 / 21 22 23 / 31 32 33.")
    while best_move(board, turn) is not None:
        if turn == "X":
            try:
                cell = cell_of(input("Your square: "))
            except ValueError as err:
                print(err)
                continue
            if board[cell] != " ":
                print("That square is taken.")
                continue
        else:
            cell = best_move(board, turn)
            print("MOVE", coord(cell))
        board, turn = place(board, cell, turn), other(turn)
        print(board_lines(board), "\n")
    print(f"{winner(board)} wins." if winner(board) else "Draw.")
