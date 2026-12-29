// Copyright (c) 2017 The Bitcoin Developers
// Copyright (c) 2017-2022 The Bitcoin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <qt/bitcoinaddressvalidator.h>
#include <qt/test/bitcoinaddressvalidatortests.h>

#include <chainparams.h>
#include <cashaddrenc.h>
#include <config.h>

#include <QValidator>

void BitcoinAddressValidatorTests::inputTests() {
    const auto params = CreateChainParams(CBaseChainParams::MAIN);
    BitcoinAddressEntryValidator v(nullptr);

    int unused = 0;
    QString in;

    // Empty string is intermediate.
    in = "";
    QVERIFY(v.validate(in, unused) == QValidator::Intermediate);

    // invalid base58 because of I, invalid cashaddr, currently considered valid
    // anyway.
    in = "BIIC";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // invalid base58, invalid cashaddr, currently considered valid anyway.
    in = "BITCOINCASHH";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // invalid base58 because of I, but could be a cashaddr prefix
    in = "BITC";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // invalid base58, valid cashaddr
    in = "BITCOINCASH:QP";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // invalid base58, valid cashaddr, lower case
    in = "bitcoincash:qp";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // invalid base58, valid cashaddr, mixed case
    in = "bItCoInCaSh:Qp";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // valid base58, invalid cash
    in = "BBBBBBBBBBBBBB";
    QVERIFY(v.validate(in, unused) == QValidator::Acceptable);

    // Only alphanumeric chars are accepted.
    in = "%";
    QVERIFY(v.validate(in, unused) == QValidator::Invalid);
}

void BitcoinAddressValidatorTests::tokenAddressNormalization() {
    struct RestoreEncoding {
        bool saved = GetConfig().UseCashAddrEncoding();
        ~RestoreEncoding() { GetMutableConfig().SetCashAddrEncoding(saved); }
    } restore;
    BitcoinAddressCheckValidator validator(nullptr);
    for (bool cash : {true, false}) {
        GetMutableConfig().SetCashAddrEncoding(cash);
        for (const auto &item : {CashAddrContent{TOKEN_PUBKEY_TYPE, std::vector<uint8_t>(20, 1)},
                                 CashAddrContent{TOKEN_SCRIPT_TYPE, std::vector<uint8_t>(20, 2)},
                                 CashAddrContent{TOKEN_SCRIPT_TYPE, std::vector<uint8_t>(32, 3)}}) {
            const QString address = QString::fromStdString(EncodeCashAddr("meglabitreg", item));
            QString entered = address.toUpper();
            int pos = 0;
            QCOMPARE(validator.validate(entered, pos), QValidator::Acceptable);
            QCOMPARE(entered, address);
            entered = address.section(':', 1);
            validator.fixup(entered);
            QCOMPARE(entered, address);
            entered = QString::fromStdString(EncodeCashAddr("meglabit", item));
            QCOMPARE(validator.validate(entered, pos), QValidator::Invalid);
        }
    }
}
