# State in the Claude app

A later chat cannot see an earlier chat's working files, so records must live somewhere the user can see.

- **Config and reference files:** keep them in a Claude Project.
- **Records:** keep one spreadsheet with tabs `accounts`, `outreach` and `crm`, in the format the user chose.
- **At the start of a run:** save the `accounts` and `outreach` tabs as CSV files, then `sp import --config <name> --kind accounts --file accounts.csv` and `sp import --config <name> --kind outreach --file outreach.csv`.
- **At the end of a run:** `sp export --config <name>` writes `accounts.csv`, `outreach.csv` and `crm.csv`. Update the tabs from them and tell the user which tabs changed.

Call scorecard history is not carried between chats by the CSV tabs: give the post-call stage the earlier notes as well as the new ones.
