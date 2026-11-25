use crate::blocks::IrBlock;
use crate::ops::IrOp;
use crate::values::IrValue;
use crate::IrExpr;

#[cfg(test)]
use crate::ArmMode;

pub struct Optimizer {
    enabled: bool,
}

impl Optimizer {
    pub fn new() -> Self {
        Self { enabled: true }
    }

    pub fn with_enabled(enabled: bool) -> Self {
        Self { enabled }
    }

    pub fn run(&self, blocks: &mut [IrBlock]) {
        if !self.enabled {
            return;
        }
        self.constant_folding(blocks);
    }

    fn constant_folding(&self, blocks: &mut [IrBlock]) {
        for block in blocks.iter_mut() {
            for stmt in block.statements.iter_mut() {
                self.fold_expr(stmt);
            }
        }
    }

    fn fold_expr(&self, expr: &mut IrExpr) {
        if !self.enabled {
            return;
        }
        if let IrExpr::Op(op, args) = expr {
            if let Some(c) = self.fold_op(op, args) {
                *expr = IrExpr::Value(IrValue::Constant(c));
            }
        }
    }

    fn fold_op(&self, op: &IrOp, args: &[IrExpr]) -> Option<u32> {
        if args.len() != 2 {
            return None;
        }
        let IrExpr::Value(IrValue::Constant(a)) = &args[0] else {
            return None;
        };
        let IrExpr::Value(IrValue::Constant(b)) = &args[1] else {
            return None;
        };
        Some(match op {
            IrOp::Add => a.wrapping_add(*b),
            IrOp::Sub => a.wrapping_sub(*b),
            IrOp::And => a & b,
            IrOp::Or => a | b,
            IrOp::Xor => a ^ b,
            IrOp::Shl => a << b,
            IrOp::Shr => a >> b,
            _ => return None,
        })
    }
}

impl Default for Optimizer {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::blocks::IrBlock;

    fn make_const_expr(val: u32) -> IrExpr {
        IrExpr::Value(IrValue::Constant(val))
    }

    fn make_op_expr(op: IrOp, args: Vec<IrExpr>) -> IrExpr {
        IrExpr::Op(op, args)
    }

    fn make_block(label: &str, statements: Vec<IrExpr>) -> IrBlock {
        IrBlock {
            label: label.to_string(),
            statements,
            predecessors: vec![],
            successors: vec![],
            mode: ArmMode::Arm,
        }
    }

    // ==================== POSITIVE TESTS: Each foldable operation ====================

    #[test]
    fn test_fold_add() {
        let mut expr = make_op_expr(IrOp::Add, vec![make_const_expr(10), make_const_expr(32)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(42));
    }

    #[test]
    fn test_fold_add_overflow() {
        // Test wrapping behavior on overflow
        let mut expr = make_op_expr(
            IrOp::Add,
            vec![make_const_expr(u32::MAX), make_const_expr(1)],
        );
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(0)); // Wraps around
    }

    #[test]
    fn test_fold_sub() {
        let mut expr = make_op_expr(IrOp::Sub, vec![make_const_expr(100), make_const_expr(58)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(42));
    }

    #[test]
    fn test_fold_sub_underflow() {
        // Test wrapping behavior on underflow
        let mut expr = make_op_expr(IrOp::Sub, vec![make_const_expr(0), make_const_expr(1)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(u32::MAX)); // Wraps around
    }

    #[test]
    fn test_fold_and() {
        let mut expr = make_op_expr(
            IrOp::And,
            vec![make_const_expr(0xFF), make_const_expr(0xF0)],
        );
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(0xF0));
    }

    #[test]
    fn test_fold_or() {
        let mut expr = make_op_expr(IrOp::Or, vec![make_const_expr(0x0F), make_const_expr(0xF0)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(0xFF));
    }

    #[test]
    fn test_fold_xor() {
        let mut expr = make_op_expr(
            IrOp::Xor,
            vec![make_const_expr(0xFF), make_const_expr(0x0F)],
        );
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(0xF0));
    }

    #[test]
    fn test_fold_shl() {
        let mut expr = make_op_expr(IrOp::Shl, vec![make_const_expr(1), make_const_expr(5)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(32));
    }

    #[test]
    fn test_fold_shr() {
        let mut expr = make_op_expr(IrOp::Shr, vec![make_const_expr(64), make_const_expr(2)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        assert_eq!(expr, make_const_expr(16));
    }

    // ==================== NEGATIVE TESTS: What must NOT fold ====================

    #[test]
    fn test_no_fold_non_constant_operand() {
        // One operand is a register, not a constant
        let mut expr = make_op_expr(IrOp::Add, vec![make_const_expr(10), IrExpr::register(0)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Add, _)));
    }

    #[test]
    fn test_no_fold_both_non_constant() {
        // Both operands are registers
        let mut expr = make_op_expr(IrOp::Add, vec![IrExpr::register(0), IrExpr::register(1)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Add, _)));
    }

    #[test]
    fn test_no_fold_mul() {
        // Mul is not implemented for folding
        let mut expr = make_op_expr(IrOp::Mul, vec![make_const_expr(6), make_const_expr(7)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Mul, _)));
    }

    #[test]
    fn test_no_fold_div() {
        // Div is not implemented (and would need division-by-zero check)
        let mut expr = make_op_expr(IrOp::Div, vec![make_const_expr(42), make_const_expr(1)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Div, _)));
    }

    #[test]
    fn test_no_fold_division_by_zero() {
        // Even if we implemented div, this would be undefined
        let mut expr = make_op_expr(IrOp::Div, vec![make_const_expr(42), make_const_expr(0)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged (not folded)
        assert!(matches!(expr, IrExpr::Op(IrOp::Div, _)));
    }

    #[test]
    fn test_no_fold_rem() {
        // Rem is not implemented
        let mut expr = make_op_expr(IrOp::Rem, vec![make_const_expr(10), make_const_expr(3)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Rem, _)));
    }

    #[test]
    fn test_no_fold_asr() {
        // Asr is not implemented
        let mut expr = make_op_expr(IrOp::Asr, vec![make_const_expr(64), make_const_expr(2)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Asr, _)));
    }

    #[test]
    fn test_no_fold_ror() {
        // Ror is not implemented
        let mut expr = make_op_expr(IrOp::Ror, vec![make_const_expr(0xFF), make_const_expr(4)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged
        assert!(matches!(expr, IrExpr::Op(IrOp::Ror, _)));
    }

    #[test]
    fn test_no_fold_comparisons() {
        // Comparison ops are not implemented for folding
        for op in [IrOp::Eq, IrOp::Ne, IrOp::Lt, IrOp::Le, IrOp::Gt, IrOp::Ge] {
            let mut expr = make_op_expr(op, vec![make_const_expr(1), make_const_expr(2)]);
            let optimizer = Optimizer::new();
            optimizer.fold_expr(&mut expr);
            assert!(
                matches!(expr, IrExpr::Op(_, _)),
                "Op {:?} should not fold",
                op
            );
        }
    }

    #[test]
    fn test_no_fold_unary_ops() {
        // Unary ops are not implemented
        for op in [IrOp::Neg, IrOp::Not] {
            let mut expr = make_op_expr(op, vec![make_const_expr(42)]);
            let optimizer = Optimizer::new();
            optimizer.fold_expr(&mut expr);
            assert!(
                matches!(expr, IrExpr::Op(_, _)),
                "Op {:?} should not fold",
                op
            );
        }
    }

    #[test]
    fn test_no_fold_extend_ops() {
        // Extend ops are not implemented
        for op in [IrOp::ZeroExtend, IrOp::SignExtend, IrOp::Truncate] {
            let mut expr = make_op_expr(op, vec![make_const_expr(42)]);
            let optimizer = Optimizer::new();
            optimizer.fold_expr(&mut expr);
            assert!(
                matches!(expr, IrExpr::Op(_, _)),
                "Op {:?} should not fold",
                op
            );
        }
    }

    #[test]
    fn test_no_fold_wrong_arg_count() {
        // Single argument
        let mut expr1 = make_op_expr(IrOp::Add, vec![make_const_expr(42)]);
        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut expr1);
        assert!(matches!(expr1, IrExpr::Op(IrOp::Add, _)));

        // Three arguments
        let mut expr2 = make_op_expr(
            IrOp::Add,
            vec![make_const_expr(1), make_const_expr(2), make_const_expr(3)],
        );
        optimizer.fold_expr(&mut expr2);
        assert!(matches!(expr2, IrExpr::Op(IrOp::Add, _)));

        // Zero arguments
        let mut expr3 = make_op_expr(IrOp::Add, vec![]);
        optimizer.fold_expr(&mut expr3);
        assert!(matches!(expr3, IrExpr::Op(IrOp::Add, _)));
    }

    // ==================== OPTIMIZER DISABLE FLAG TESTS ====================

    #[test]
    fn test_optimizer_disabled_no_fold() {
        let mut expr = make_op_expr(IrOp::Add, vec![make_const_expr(10), make_const_expr(32)]);
        let optimizer = Optimizer::with_enabled(false);
        optimizer.fold_expr(&mut expr);
        // Should remain unchanged when disabled
        assert!(matches!(expr, IrExpr::Op(IrOp::Add, _)));
    }

    #[test]
    fn test_optimizer_disabled_run_on_blocks() {
        let block = make_block(
            "test",
            vec![
                make_op_expr(IrOp::Add, vec![make_const_expr(1), make_const_expr(2)]),
                make_op_expr(
                    IrOp::And,
                    vec![make_const_expr(0xFF), make_const_expr(0x0F)],
                ),
            ],
        );

        let mut blocks = vec![block];
        let optimizer = Optimizer::with_enabled(false);
        optimizer.run(&mut blocks);

        // Both expressions should remain as Ops, not folded to constants
        assert!(matches!(blocks[0].statements[0], IrExpr::Op(IrOp::Add, _)));
        assert!(matches!(blocks[0].statements[1], IrExpr::Op(IrOp::And, _)));
    }

    #[test]
    fn test_optimizer_enabled_by_default() {
        let block = make_block(
            "test",
            vec![make_op_expr(
                IrOp::Add,
                vec![make_const_expr(10), make_const_expr(32)],
            )],
        );

        let mut blocks = vec![block];
        let optimizer = Optimizer::new(); // Default should be enabled
        optimizer.run(&mut blocks);

        // Should be folded
        assert_eq!(blocks[0].statements[0], make_const_expr(42));
    }

    // ==================== INTEGRATION TESTS ====================

    #[test]
    fn test_run_on_multiple_blocks() {
        let blocks = vec![
            make_block(
                "block1",
                vec![make_op_expr(
                    IrOp::Add,
                    vec![make_const_expr(1), make_const_expr(2)],
                )],
            ),
            make_block(
                "block2",
                vec![make_op_expr(
                    IrOp::Mul,
                    vec![make_const_expr(3), make_const_expr(4)],
                )],
            ),
        ];

        let mut blocks = blocks;
        let optimizer = Optimizer::new();
        optimizer.run(&mut blocks);

        // First block: should fold
        assert_eq!(blocks[0].statements[0], make_const_expr(3));

        // Second block: Mul should NOT fold
        assert!(matches!(blocks[1].statements[0], IrExpr::Op(IrOp::Mul, _)));
    }

    #[test]
    fn test_nested_expressions() {
        // Nested ops: outer should not fold because inner is not yet a constant
        let inner = make_op_expr(IrOp::Add, vec![make_const_expr(1), make_const_expr(2)]);
        let mut outer = make_op_expr(IrOp::Mul, vec![inner, make_const_expr(10)]);

        let optimizer = Optimizer::new();
        optimizer.fold_expr(&mut outer);

        // Outer Mul should not fold (even though inner could fold, we only do one pass)
        assert!(matches!(outer, IrExpr::Op(IrOp::Mul, _)));
    }
}
