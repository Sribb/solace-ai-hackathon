"""Workflows: when something happens, do the next step without being asked.

  triggers.py  the events, and the blanks each one can fill into a message
  actions.py   what a step can do
  ideas.py     ready-made ones to start from
  engine.py    fire(event, hospital, context) runs the ones that match
  phi.py       keeps names, phone numbers and the like out of every step
  storage.py   where they are kept

Two rules hold for everything listed here. Every event is one the app really fires, and
every step leaves something a person can see. A test checks the first one.
"""
