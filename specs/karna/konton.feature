# language: sv
Egenskap: Kontonummer följer BAS struktur

  Scenario: Ett giltigt konto får sin klass
    Givet kontonumret "1930"
    När det tolkas
    Så är kontoklassen 1 och kontot hör till balansräkningen

  Scenario: Ett resultatkonto känns igen
    Givet kontonumret "5010"
    När det tolkas
    Så hör kontot till resultaträkningen

  Abstrakt Scenario: Omöjliga kontonummer avvisas
    Givet kontonumret "<nummer>"
    När det tolkas
    Så avvisas det

    Exempel:
      | nummer |
      | 0999   |
      | 9000   |
      | 193    |
      | 19300  |
      | abcd   |
