// Local CSR contract only. No DMA engine, HBM or NAND model required.
module tb_fw_dma;
    bit clk, rst_n, reg_valid, reg_write;
    logic reg_ready, irq;
    logic [19:0] reg_addr;
    logic [31:0] reg_wdata, reg_rdata, cp_valid, cp_ready, er_valid, dn_valid;
    logic [3:0] reg_strb;
    logic [75:0] cp_d;
    logic [31:0][7:0] dn_tag;
    logic [31:0][3:0] dn_err, er_code;
    logic [31:0][21:0] er_page;
    logic [31:0][1:0] er_lane;
    dma_regs dut (.clk,.rst_n,.reg_valid,.reg_ready,.reg_write,.reg_addr,.reg_wdata,.reg_strb,.reg_rdata,
        .irq,.cp_valid,.cp_ready,.cp_d,.dn_valid,.dn_tag,.dn_err,.er_valid,.er_page,.er_lane,.er_code);
    always #1 clk=~clk;
    initial #4000 $fatal(1,"register handshakes timed out");
    task automatic access(input bit wr,input logic [19:0] a,input logic [31:0] v);
        reg_addr=a; reg_wdata=wr?v:0; reg_write=wr; reg_valid=1;
        do @(negedge clk); while (!reg_ready);
        if (!wr && reg_rdata!==v) $fatal(1,"read %h got %h expected %h",a,reg_rdata,v);
        reg_valid=0;
        @(negedge clk);
    endtask
    initial begin
        rst_n=1; reg_strb=15; cp_ready=0; dn_valid=0; er_valid=0;
        @(negedge clk); rst_n=0; repeat(4) @(negedge clk); rst_n=1;
        repeat(4) @(negedge clk);
        access(0,'h00,'h444d4101); access(0,'h04,'h420);
        access(0,'h60,0); access(0,'h64,0); access(0,'h5c,64); access(0,'h68,16);
        $display("PASS reset");
        reg_strb=3; access(1,'h10,'hff); reg_strb=15; access(0,'h10,0);
        access(1,'h10,'h55); access(0,'h10,'h55);
        $display("PASS full_word");
        access(1,'h08,3);
        access(0,'h20,'hffffffff);
        access(1,'h14,'h01800042); access(1,'h18,'h1234); access(1,'h1c,'h810002);
        access(1,'h20,8);
        if (cp_valid!==8 || cp_d!=={8'h81,3'b001,22'h42,2'd2,25'h1234,16'd2}) $fatal(1,"command packing");
        access(0,'h20,0);
        access(1,'h20,16); access(0,'h24,16); access(1,'h24,16); access(0,'h24,0);
        if(cp_valid!==8) $fatal(1,"stalled command lost");
        cp_ready='1; repeat(3) @(negedge clk);
        $display("PASS descriptor_and_refusal");
        er_valid[3]=1; er_page[3]=22'h42; er_lane[3]=2; er_code[3]=4;
        @(negedge clk); er_valid=0; repeat(48) @(negedge clk);
        dn_valid[3]=1; dn_tag[3]=8'h81; dn_err[3]=4;
        @(negedge clk); dn_valid=0; repeat(48) @(negedge clk);
        if (!irq) $fatal(1,"no interrupt");
        access(0,'h0c,3); access(0,'h2c,'h80038104); access(0,'h2c,0);
        $display("PASS done_pop");
        access(0,'h30,'h80800042); access(0,'h30,'h80800042);
        access(0,'h34,'h00030004); access(0,'h30,0); access(0,'h34,0);
        access(0,'h0c,0);
        if (irq) $fatal(1,"irq stayed after drain");
        $display("PASS error_peek_pop");
        access(1,'h40,8); repeat(15) @(negedge clk);
        access(0,'h0c,8); access(1,'h0c,8); access(0,'h0c,0);
        $display("PASS window_w1c");
        $finish;
    end
endmodule
