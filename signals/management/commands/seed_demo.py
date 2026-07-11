from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
import random
from signals.models import Signal, SourceTrader, SourcePlatform

class Command(BaseCommand):
    help = 'Seed demo signals for FX Pulse'

    def handle(self, *args, **kwargs):
        # Create platforms
        p1, _ = SourcePlatform.objects.get_or_create(name='Myfxbook', defaults={'url': 'https://myfxbook.com', 'is_active': True})
        p2, _ = SourcePlatform.objects.get_or_create(name='Zulutrade', defaults={'url': 'https://zulutrade.com', 'is_active': True})
        p3, _ = SourcePlatform.objects.get_or_create(name='eToro', defaults={'url': 'https://etoro.com', 'is_active': True})

        # Create traders
        t1, _ = SourceTrader.objects.get_or_create(username='goldmaster_fx', defaults={
            'platform': p1, 'display_name': 'GoldMaster FX',
            'win_rate': 78.5, 'total_signals': 312, 'total_pips': 4820, 'monthly_pips': 380, 'verified': True
        })
        t2, _ = SourceTrader.objects.get_or_create(username='pipsurgeon', defaults={
            'platform': p2, 'display_name': 'PipSurgeon',
            'win_rate': 74.2, 'total_signals': 201, 'total_pips': 3150, 'monthly_pips': 290, 'verified': True
        })
        t3, _ = SourceTrader.objects.get_or_create(username='forex_oracle', defaults={
            'platform': p3, 'display_name': 'Forex Oracle',
            'win_rate': 71.8, 'total_signals': 178, 'total_pips': 2760, 'monthly_pips': 210, 'verified': False
        })

        traders = [t1, t2, t3]
        pairs_data = [
            ('XAUUSD', 2310.50, 2295.00, 2328.00, 2340.00, 2355.00),
            ('EURUSD', 1.08520, 1.08200, 1.08850, 1.09100, 1.09400),
            ('GBPUSD', 1.27350, 1.26900, 1.27850, 1.28200, 1.28700),
            ('USDJPY', 149.850, 150.500, 149.200, 148.800, 148.200),
            ('USOIL', 78.50, 76.80, 80.20, 81.50, 83.00),
            ('GBPJPY', 191.50, 190.20, 192.80, 193.50, 194.20),
        ]

        now = timezone.now()
        created = 0

        # Historical closed signals
        for i in range(40):
            pair_info = random.choice(pairs_data)
            pair, entry, sl, tp1, tp2, tp3 = pair_info
            direction = random.choice(['buy', 'sell'])
            result = 'win' if random.random() < 0.74 else 'loss'
            pips = random.randint(30, 180) if result == 'win' else random.randint(-80, -20)
            opened = now - timedelta(days=random.randint(2, 60))
            closed = opened + timedelta(hours=random.randint(4, 48))
            Signal.objects.create(
                source_trader=random.choice(traders),
                pair=pair,
                direction=direction,
                entry_price=entry,
                stop_loss=sl if direction == 'buy' else tp1,
                take_profit_1=tp1 if direction == 'buy' else sl,
                take_profit_2=tp2,
                take_profit_3=tp3,
                status='closed',
                result=result,
                pips_gained=abs(pips),
                tier=random.choice(['free', 'vip']),
                analysis=f"Confluence of key support/resistance at {entry}. RSI oversold, trend continuation expected.",
                opened_at=opened,
                closed_at=closed,
                telegram_sent=True,
            )
            created += 1

        # Live signals
        for pair_info in [pairs_data[0], pairs_data[1], pairs_data[2]]:
            pair, entry, sl, tp1, tp2, tp3 = pair_info
            Signal.objects.create(
                source_trader=random.choice(traders),
                pair=pair,
                direction='buy',
                entry_price=entry,
                stop_loss=sl,
                take_profit_1=tp1,
                take_profit_2=tp2,
                take_profit_3=tp3,
                status='open',
                result='pending',
                pips_gained=0,
                tier=random.choice(['free', 'vip']),
                analysis=f"Strong bullish setup on {pair}. Entry at key demand zone.",
                opened_at=now - timedelta(hours=random.randint(1, 6)),
            )
            created += 1

        self.stdout.write(self.style.SUCCESS(f'Created {created} demo signals + traders + platforms.'))
